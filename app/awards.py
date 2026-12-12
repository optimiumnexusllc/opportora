"""Base des résultats d'attribution : intelligence concurrentielle et prix de référence.

Sources :
- Banque mondiale, contrats majeurs attribués (données ouvertes, sans clé) ;
- portails au standard Open Contracting (OCDS) : attributions et fournisseurs retenus ;
- import CSV ou Excel (journaux des marchés publics, avis d'attribution des autorités de régulation).
"""
from __future__ import annotations

import hashlib
import io
import logging
import statistics
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .countries import COUNTRIES, code_from_name
from .engines.analyzers import classify
from .engines.base import normalize
from .fx import to_usd
from .models import Award

log = logging.getLogger("opportora.awards")
WB_AWARDS_URL = "https://finances.worldbank.org/resource/kdui-wcs3.json"  # Major Contract Awards (Socrata)


@dataclass
class AwardRow:
    title: str
    country: str
    supplier: str = ""
    buyer: str = ""
    amount: float | None = None
    currency: str = ""
    awarded_at: datetime | None = None
    reference: str = ""
    supplier_country: str = ""
    method: str = ""
    url: str = ""


def fingerprint(source: str, r: AwardRow) -> str:
    key = f"{source}|{r.reference}|{normalize(r.title)[:200]}|{normalize(r.supplier)}|{r.amount}"
    return hashlib.sha256(key.encode()).hexdigest()


def save(db: Session, source: str, rows: list[AwardRow]) -> int:
    added = 0
    for r in rows:
        if r.country not in COUNTRIES or not r.title.strip():
            continue
        fp = fingerprint(source, r)
        if db.scalar(select(Award.id).where(Award.fingerprint == fp)):
            continue
        cur = r.currency or COUNTRIES[r.country].currency
        db.add(Award(fingerprint=fp, source=source[:60], country=r.country, buyer=r.buyer[:300], title=r.title[:2000],
                     reference=r.reference[:200], supplier=r.supplier.strip()[:300], supplier_country=r.supplier_country[:2],
                     amount=r.amount, currency=cur, amount_usd=to_usd(r.amount, cur) if r.amount else None,
                     method=r.method[:80], awarded_at=r.awarded_at, categories=classify(r.title), url=r.url[:2000]))
        added += 1
    db.commit()
    return added


# ------------------------------------------------------------------------------ collecte ---
def _dt(v) -> datetime | None:
    from .engines.collector_api import _date

    return _date(v)


async def fetch_worldbank(days_back: int = 30, limit: int = 5000, client: httpx.AsyncClient | None = None) -> list[AwardRow]:
    since = (datetime.now(UTC) - timedelta(days=days_back)).strftime("%Y-%m-%dT00:00:00")
    params = {"$limit": limit, "$order": "contract_signing_date DESC", "$where": f"contract_signing_date >= '{since}'"}
    own = client is None
    client = client or httpx.AsyncClient(timeout=90)
    try:
        r = await client.get(WB_AWARDS_URL, params=params)
        r.raise_for_status()
        data = r.json()
    finally:
        if own:
            await client.aclose()
    out = []
    for d in data:
        code = (d.get("borrower_country_code") or "").upper()
        code = code if code in COUNTRIES else code_from_name(d.get("borrower_country", ""))
        if code not in COUNTRIES:
            continue
        try:
            amount = float(d.get("total_contract_amount_usd") or 0) or None
        except ValueError:
            amount = None
        out.append(AwardRow(title=(d.get("contract_description") or d.get("project_name") or "").strip(), country=code,
                            supplier=d.get("supplier", ""), buyer=d.get("project_name", ""), amount=amount, currency="USD",
                            awarded_at=_dt(d.get("contract_signing_date")),
                            reference=d.get("wb_contract_number") or d.get("borrower_contract_reference_number", ""),
                            supplier_country=(d.get("supplier_country_code") or "")[:2].upper(),
                            method=d.get("procurement_method", ""),
                            url=f"https://projects.worldbank.org/en/projects-operations/project-detail/{d.get('project_id', '')}"))
    return out


def from_ocds(releases: list[dict], country: str) -> list[AwardRow]:
    """Attributions contenues dans des releases OCDS (awards[].suppliers, awards[].value)."""
    out = []
    for rel in releases:
        tender = rel.get("tender") or {}
        buyer = (rel.get("buyer") or {}).get("name") or (tender.get("procuringEntity") or {}).get("name", "")
        for a in rel.get("awards") or []:
            if a.get("status") not in (None, "", "active"):
                continue
            value = a.get("value") or {}
            for sup in a.get("suppliers") or [{}]:
                try:
                    amount = float(value.get("amount")) if value.get("amount") not in (None, "") else None
                except (TypeError, ValueError):
                    amount = None
                out.append(AwardRow(title=(a.get("title") or tender.get("title") or "").strip(), country=country,
                                    supplier=sup.get("name", ""), buyer=buyer, amount=amount,
                                    currency=value.get("currency", ""), awarded_at=_dt(a.get("date") or rel.get("date")),
                                    reference=a.get("id") or rel.get("ocid", ""),
                                    method=tender.get("procurementMethodDetails") or tender.get("procurementMethod", "")))
    return out


async def collect(db: Session) -> dict:
    """Collecte quotidienne des attributions (sources ouvertes)."""
    stats = {}
    try:
        stats["worldbank"] = save(db, "worldbank", await fetch_worldbank())
    except Exception as exc:  # noqa: BLE001
        log.warning("attributions Banque mondiale indisponibles : %s", exc)
        stats["worldbank"] = f"erreur: {type(exc).__name__}"
    return stats


# ------------------------------------------------------------------------------ import ---
HEADERS = {
    "title": ("objet", "intitule", "designation", "description", "title", "contract description"),
    "supplier": ("attributaire", "titulaire", "entreprise retenue", "fournisseur", "adjudicataire", "supplier", "awardee", "contractor"),
    "buyer": ("autorite contractante", "acheteur", "maitre d'ouvrage", "buyer", "procuring entity"),
    "amount": ("montant", "prix", "amount", "contract amount", "value"),
    "currency": ("devise", "monnaie", "currency"),
    "date": ("date d'attribution", "date de signature", "date", "award date", "signing date"),
    "reference": ("reference", "numero", "n° du marche", "contract number"),
    "country": ("pays", "country"),
}


def read_table(filename: str, data: bytes, default_country: str) -> list[AwardRow]:
    from .gonogo import parse_number
    from .plans import parse_date

    if filename.lower().endswith(".xlsx") or data.startswith(b"PK\x03\x04"):
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        table = [list(r) for ws in wb.worksheets for r in ws.iter_rows(values_only=True)]
    else:
        import csv

        text = data.decode("utf-8-sig", errors="replace")
        table = list(csv.reader(io.StringIO(text), delimiter=max(";,\t", key=text[:8000].count)))
    for start in range(min(15, len(table))):
        cols: dict[str, int] = {}
        for i, h in enumerate(table[start]):
            hn = normalize(str(h or ""))
            for field, names in HEADERS.items():
                if field not in cols and any(n in hn for n in names):
                    cols[field] = i
                    break
        if "title" in cols and ("supplier" in cols or "amount" in cols):
            break
    else:
        return []
    out = []
    for raw in table[start + 1:][:20000]:
        cells = list(raw) + [None] * 12

        def cell(f, cells=cells):
            return cells[cols[f]] if f in cols else None

        title = str(cell("title") or "").strip()
        if len(title) < 6:
            continue
        a = cell("amount")
        amount = float(a) if isinstance(a, (int, float)) else (parse_number("".join(ch for ch in str(a) if ch.isdigit() or ch in " .,")) if a else None)
        cc = str(cell("country") or "").strip().upper()
        out.append(AwardRow(title=title, country=cc if cc in COUNTRIES else default_country,
                            supplier=str(cell("supplier") or "").strip(), buyer=str(cell("buyer") or "").strip(),
                            amount=amount, currency=str(cell("currency") or "").strip().upper()[:3],
                            awarded_at=parse_date(cell("date")), reference=str(cell("reference") or "").strip()))
    return out


# ------------------------------------------------------------------------------ analyse ---
def search(db: Session, q: str = "", country: str = "", sector: str = "", supplier: str = "", limit: int = 200):
    query = select(Award)
    if q:
        like = f"%{q.strip()[:80]}%"
        query = query.where(or_(Award.title.ilike(like), Award.buyer.ilike(like)))
    if country in COUNTRIES:
        query = query.where(Award.country == country)
    if supplier:
        query = query.where(Award.supplier.ilike(f"%{supplier.strip()[:80]}%"))
    rows = list(db.scalars(query.order_by(Award.awarded_at.desc().nullslast(), Award.id.desc()).limit(2000 if sector else limit)))
    if sector:
        rows = [a for a in rows if sector in (a.categories or [])][:limit]
    return rows


def stats(rows: list[Award]) -> dict:
    amounts = sorted(a.amount_usd for a in rows if a.amount_usd)
    winners: dict[str, list[float]] = {}
    for a in rows:
        if a.supplier:
            winners.setdefault(a.supplier.strip(), []).append(a.amount_usd or 0)
    top = sorted(winners.items(), key=lambda kv: (len(kv[1]), sum(kv[1])), reverse=True)[:10]
    buyers: dict[str, int] = {}
    for a in rows:
        if a.buyer:
            buyers[a.buyer] = buyers.get(a.buyer, 0) + 1
    return {
        "count": len(rows),
        "median_usd": round(statistics.median(amounts)) if amounts else None,
        "p25_usd": round(amounts[len(amounts) // 4]) if len(amounts) >= 4 else None,
        "p75_usd": round(amounts[(3 * len(amounts)) // 4]) if len(amounts) >= 4 else None,
        "top_suppliers": [{"name": n, "wins": len(v), "total_usd": round(sum(v))} for n, v in top],
        "top_buyers": sorted(buyers.items(), key=lambda kv: kv[1], reverse=True)[:5],
    }


def benchmark(db: Session, tender) -> dict | None:
    """Prix de référence et concurrents probables pour un appel d'offres : attributions passées du même secteur,
    dans le même pays (ou la même zone si le pays manque de données)."""
    cats = set(tender.categories or [])
    if not cats:
        return None
    base = list(db.scalars(select(Award).where(Award.country == tender.country).order_by(Award.id.desc()).limit(3000)))
    similar = [a for a in base if cats & set(a.categories or [])]
    scope = "country"
    if len(similar) < 5:
        from .countries import zone_of

        zone = zone_of(tender.country)
        neighbours = [c for c in COUNTRIES if zone_of(c) == zone]
        base = list(db.scalars(select(Award).where(Award.country.in_(neighbours)).order_by(Award.id.desc()).limit(5000)))
        similar = [a for a in base if cats & set(a.categories or [])]
        scope = "zone"
    if len(similar) < 3:
        return None
    s = stats(similar)
    s["scope"] = scope
    return s


def total(db: Session) -> int:
    return db.scalar(select(func.count(Award.id))) or 0
