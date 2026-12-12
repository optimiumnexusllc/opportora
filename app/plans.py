"""Plans de passation des marchés (PPM) : les marchés que les acheteurs publics prévoient de lancer.

Dans l'UEMOA et la CEMAC, chaque autorité contractante publie en début d'année son plan de passation.
En le lisant, Opportora annonce un marché plusieurs mois avant l'avis d'appel d'offres : le temps de
préparer ses références, ses attestations et ses partenaires.

Import : CSV, Excel (.xlsx) ou PDF (le PDF est lu par l'IA, ou par règles pour les tableaux simples).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .countries import COUNTRIES, zone_of
from .engines.analyzers import classify
from .engines.base import normalize
from .fx import to_usd
from .gonogo import parse_number
from .matching import is_match
from .models import Company, PlanMatch, PlannedProcurement, Tender

log = logging.getLogger("opportora.plans")
MAX_ROWS = 5000
HORIZON_DAYS = 270  # alertes pour les marchés prévus dans les 9 prochains mois

HEADERS = {
    "title": ("objet", "intitule", "designation", "description", "libelle", "nature des prestations", "title", "subject"),
    "buyer": ("autorite contractante", "acheteur", "maitre d'ouvrage", "structure", "ministere", "entite", "buyer",
              "procuring entity", "contracting authority"),
    "method": ("mode de passation", "methode", "procedure", "mode", "method", "procurement method"),
    "amount": ("montant", "cout estimatif", "budget", "estimation", "montant previsionnel", "amount", "estimated cost",
               "estimated amount"),
    "currency": ("devise", "monnaie", "currency"),
    "launch": ("date de lancement", "lancement", "date prevue", "date previsionnelle", "publication de l'avis",
               "date de publication", "launch", "planned date", "invitation"),
    "country": ("pays", "country"),
}


@dataclass
class PlanRow:
    title: str
    buyer: str = ""
    method: str = ""
    amount: float | None = None
    currency: str = ""
    launch: datetime | None = None
    country: str = ""


def _header_map(header: list[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for i, h in enumerate(header):
        hn = normalize(str(h or ""))
        for field, names in HEADERS.items():
            if field not in found and any(n in hn for n in names):
                found[field] = i
                break
    return found


MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
          "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "january": 1, "february": 2, "march": 3,
          "april": 4, "may": 5, "june": 6, "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
          "december": 12, "janv": 1, "fev": 2, "avr": 4, "juil": 7, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
QUARTERS = {"t1": 2, "t2": 5, "t3": 8, "t4": 11, "q1": 2, "q2": 5, "q3": 8, "q4": 11}


def parse_date(value, year: int | None = None) -> datetime | None:
    """Dates de PPM : 15/03/2027, 2027-03-15, mars 2027, T2 2027, 2e trimestre…"""
    if isinstance(value, datetime):
        return value.replace(tzinfo=value.tzinfo or UTC)
    s = normalize(str(value or ""))
    if not s:
        return None
    m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y += 2000 if y < 100 else 0
        try:
            return datetime(y, mo, d, tzinfo=UTC)
        except ValueError:
            return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=UTC)
    y = re.search(r"(20\d{2})", s)
    yy = int(y.group(1)) if y else year
    for name, month in MONTHS.items():
        if re.search(rf"\b{name}", s) and yy:
            return datetime(yy, month, 15, tzinfo=UTC)
    m = re.search(r"\b([tq][1-4])\b", s) or re.search(r"\b([1-4])(?:er|e|eme|nd|rd|th)? trimestre\b", s)
    if m and yy:
        key = m.group(1) if m.group(1).startswith(("t", "q")) else f"t{m.group(1)}"
        return datetime(yy, QUARTERS[key], 15, tzinfo=UTC)
    return None


def rows_from_table(table: list[list], default_year: int | None = None) -> list[PlanRow]:
    """Repère la ligne d'en-tête (dans les 15 premières) puis lit les lignes."""
    for start in range(min(15, len(table))):
        cols = _header_map([str(c or "") for c in table[start]])
        if "title" in cols:
            break
    else:
        return []
    out = []
    for raw in table[start + 1: start + 1 + MAX_ROWS]:
        cells = list(raw) + [None] * 10

        def cell(field, cells=cells):
            i = cols.get(field)
            return cells[i] if i is not None else None

        title = str(cell("title") or "").strip()
        if len(title) < 8:
            continue
        amount_raw = cell("amount")
        amount = float(amount_raw) if isinstance(amount_raw, (int, float)) else parse_number(
            re.sub(r"[^\d.,\s]", "", str(amount_raw or ""))) if amount_raw else None
        out.append(PlanRow(title=title[:1000], buyer=str(cell("buyer") or "").strip()[:300],
                           method=str(cell("method") or "").strip()[:60], amount=amount,
                           currency=str(cell("currency") or "").strip().upper()[:3],
                           launch=parse_date(cell("launch"), default_year), country=str(cell("country") or "").strip()))
    return out


def read_file(filename: str, data: bytes, default_year: int | None = None) -> tuple[list[PlanRow], str]:
    """(lignes, moteur). CSV et Excel lus directement ; PDF par l'IA si possible, sinon par lignes de tableau."""
    name = filename.lower()
    if name.endswith(".xlsx") or data.startswith(b"PK\x03\x04"):
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows: list[PlanRow] = []
        for ws in wb.worksheets:
            rows += rows_from_table([list(r) for r in ws.iter_rows(values_only=True)], default_year)
        return rows, "excel"
    if name.endswith(".pdf") or data.startswith(b"%PDF"):
        from .gonogo import read_pdf

        text, _pages, _ocr = read_pdf(data)
        return rows_from_pdf_text(text, default_year), "pdf"
    text = data.decode("utf-8-sig", errors="replace")
    sample = text[:8000]
    delimiter = max(";,\t", key=sample.count)  # séparateur le plus fréquent (point-virgule en France et en Afrique)
    return rows_from_table(list(csv.reader(io.StringIO(text), delimiter=delimiter)), default_year), "csv"


def rows_from_pdf_text(text: str, default_year: int | None = None) -> list[PlanRow]:
    """Tableaux de PPM extraits d'un PDF : une ligne = un objet suivi d'un montant et d'une date."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        amt = re.search(r"(\d{1,3}(?:[ .]\d{3}){2,})", line)
        if not amt or len(line) < 25:
            continue
        title = line[: amt.start()].strip(" -;|")
        title = re.sub(r"^\d+\s*", "", title)
        if len(title) < 10:
            continue
        rows.append(PlanRow(title=title[:1000], amount=parse_number(amt.group(1)),
                            launch=parse_date(line[amt.end():], default_year)))
    return rows


def fingerprint(row: PlanRow, country: str) -> str:
    key = f"{country}|{normalize(row.buyer)}|{normalize(row.title)}|{row.launch.date() if row.launch else ''}"
    return hashlib.sha256(key.encode()).hexdigest()


def import_rows(db: Session, rows: list[PlanRow], country: str, source: str, buyer: str = "",
                currency: str = "") -> tuple[int, int]:
    """Enregistre les lignes nouvelles. Renvoie (ajoutées, ignorées)."""
    added = skipped = 0
    for r in rows:
        cc = (r.country if r.country.upper() in COUNTRIES else country).upper()
        if cc not in COUNTRIES:
            skipped += 1
            continue
        r.buyer = r.buyer or buyer
        fp = fingerprint(r, cc)
        if db.scalar(select(PlannedProcurement.id).where(PlannedProcurement.fingerprint == fp)):
            skipped += 1
            continue
        cur = r.currency or currency or COUNTRIES[cc].currency
        db.add(PlannedProcurement(
            fingerprint=fp, source=source[:120], country=cc, buyer=r.buyer[:300], title=r.title, method=r.method,
            amount=r.amount, currency=cur, amount_usd=to_usd(r.amount, cur), planned_launch=r.launch,
            fiscal_year=r.launch.year if r.launch else None, categories=classify(f"{r.title} {r.method}")))
        added += 1
    db.commit()
    return added, skipped


class _PlanAsTender:
    """Vue d'un marché prévu sous la forme attendue par le moteur de rapprochement."""

    def __init__(self, p: PlannedProcurement):
        self.title, self.summary, self.raw_text = p.title, "", p.method or ""
        self.country, self.categories, self.amount_usd = p.country, p.categories, p.amount_usd
        self.international, self.local_partner, self.deadline = None, False, None
        self.zone, self.source_id = zone_of(p.country), "ppm"


def match_plans(db: Session, plans: list[PlannedProcurement] | None = None, companies: list[Company] | None = None) -> int:
    """Rapproche les marchés prévus (futurs) des entreprises abonnées."""
    from .billing import is_active

    now = datetime.now(UTC)
    if plans is None:
        plans = list(db.scalars(select(PlannedProcurement).where(
            PlannedProcurement.tender_id.is_(None),
            (PlannedProcurement.planned_launch.is_(None)) | (PlannedProcurement.planned_launch >= now - timedelta(days=30)))))
    created = 0
    for company in companies if companies is not None else db.scalars(select(Company).where(Company.suspended.is_(False))):
        if not is_active(company):
            continue
        known = set(db.scalars(select(PlanMatch.plan_id).where(PlanMatch.company_id == company.id)))
        for p in plans:
            if p.id in known:
                continue
            ok, sc, _reasons = is_match(company, _PlanAsTender(p))
            if ok:
                db.add(PlanMatch(company_id=company.id, plan_id=p.id, score=sc))
                created += 1
    db.commit()
    return created


def link_tenders(db: Session, tenders: list[Tender]) -> int:
    """Quand l'avis d'un marché prévu paraît, on relie les deux (même pays, objet proche)."""
    linked = 0
    for t in tenders:
        words = set(normalize(t.title).split()) - STOP
        if len(words) < 3:
            continue
        for p in db.scalars(select(PlannedProcurement).where(PlannedProcurement.country == t.country,
                                                             PlannedProcurement.tender_id.is_(None))):
            pw = set(normalize(p.title).split()) - STOP
            if pw and len(words & pw) / len(words | pw) >= 0.5:
                p.tender_id = t.id
                linked += 1
                break
    db.commit()
    return linked


STOP = {"de", "des", "du", "la", "le", "les", "et", "a", "au", "aux", "pour", "en", "d", "l", "of", "the", "and", "for",
        "un", "une", "sur", "dans", "with", "to"}


def due_alerts(db: Session) -> dict[int, list[PlanMatch]]:
    """Marchés prévus pas encore signalés, à lancer dans les 9 prochains mois."""
    now = datetime.now(UTC)
    out: dict[int, list[PlanMatch]] = {}
    q = select(PlanMatch).join(PlannedProcurement).where(
        PlanMatch.notified_at.is_(None), PlanMatch.status != "dismissed",
        (PlannedProcurement.planned_launch.is_(None)) | (PlannedProcurement.planned_launch <= now + timedelta(days=HORIZON_DAYS)))
    for pm in db.scalars(q):
        out.setdefault(pm.company_id, []).append(pm)
    return out


AI_PROMPT = """Extrais de ce plan de passation des marchés la liste des marchés prévus. Renvoie UNIQUEMENT un objet JSON
{"rows": [{"title": "...", "buyer": "...", "method": "...", "amount": nombre ou null, "currency": "XOF", "launch": "AAAA-MM-JJ" ou null}]}.
N'invente rien. Texte :
"""


async def rows_with_ai(text: str) -> list[PlanRow]:
    """Lecture d'un PPM en PDF par l'IA (tableaux mal extraits, colonnes fusionnées)."""
    import httpx

    from .config import get_settings
    from .engines.analyzers import _parse_json, resolve_mode

    if resolve_mode() == "rules":
        return []
    s = get_settings()
    async with httpx.AsyncClient(timeout=240) as client:
        r = await client.post(f"{s.llm_base_url.rstrip('/')}/chat/completions",
                              headers={"Authorization": f"Bearer {s.llm_api_key}"},
                              json={"model": s.llm_model, "temperature": 0, "response_format": {"type": "json_object"},
                                    "messages": [{"role": "user", "content": AI_PROMPT + text[:80_000]}]})
        r.raise_for_status()
        data = _parse_json(r.json()["choices"][0]["message"]["content"])
    out = []
    for row in (data.get("rows") or [])[:MAX_ROWS]:
        if not isinstance(row, dict) or len(str(row.get("title", ""))) < 8:
            continue
        try:
            amount = float(row["amount"]) if row.get("amount") not in (None, "") else None
        except (TypeError, ValueError):
            amount = None
        out.append(PlanRow(title=str(row["title"])[:1000], buyer=str(row.get("buyer") or "")[:300],
                           method=str(row.get("method") or "")[:60], amount=amount,
                           currency=str(row.get("currency") or "")[:3].upper(), launch=parse_date(row.get("launch"))))
    return out


def dumps_rows(rows: list[PlanRow]) -> str:
    return json.dumps([r.__dict__ | {"launch": r.launch.isoformat() if r.launch else None} for r in rows], ensure_ascii=False)
