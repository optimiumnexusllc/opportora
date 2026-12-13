"""Décision « on y va ou pas » : lecture des critères de qualification d'un appel d'offres
(caution, chiffre d'affaires, expérience, marchés similaires, visite obligatoire…), comparaison
avec la capacité déclarée de l'entreprise et son coffre-fort, verdict argumenté.

Deux moteurs, combinés :
- règles (expressions régulières françaises et anglaises), toujours disponibles ;
- modèle d'IA, s'il est configuré : il lit le dossier complet et complète ce que les règles n'ont pas trouvé.
"""
from __future__ import annotations

import io
import json
import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx

from .config import get_settings
from .engines.base import normalize
from .fx import convert

log = logging.getLogger("opportora.gonogo")

MAX_PDF = 25 * 1024 * 1024
MAX_OCR_PAGES = 40
MAX_TEXT = 400_000

# ------------------------------------------------------------------------------ montants ---
_NUM = r"(\d{1,3}(?:[   .,']\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
_MULT = r"(?:\s*(milliards?|millions?|million|billion|bn|m|k|mds?))?"
_CUR = r"\s*(f\s?cfa|fcfa|cfa|xof|xaf|francs? cfa|usd|us\$|\$|eur|euros?|€|ngn|naira|ghs|cedis?|kes|zar|rand|mad|dh|tnd|egp|gnf|cdf)"
CURRENCIES = {"f cfa": "XOF", "fcfa": "XOF", "cfa": "XOF", "francs cfa": "XOF", "franc cfa": "XOF", "xof": "XOF",
              "xaf": "XAF", "usd": "USD", "us$": "USD", "$": "USD", "eur": "EUR", "euro": "EUR", "euros": "EUR",
              "€": "EUR", "ngn": "NGN", "naira": "NGN", "ghs": "GHS", "cedi": "GHS", "cedis": "GHS", "kes": "KES",
              "zar": "ZAR", "rand": "ZAR", "mad": "MAD", "dh": "MAD", "tnd": "TND", "egp": "EGP", "gnf": "GNF",
              "cdf": "CDF"}
AMOUNT = re.compile(_NUM + _MULT + _CUR + r"|" + _CUR + r"\s*" + _NUM + _MULT, re.I)


def parse_number(raw: str) -> float | None:
    s = raw.strip().replace(" ", " ").replace(" ", " ").replace("'", " ")
    if re.fullmatch(r"\d{1,3}([ .,]\d{3})+", s):  # séparateurs de milliers seulement
        return float(re.sub(r"[ .,]", "", s))
    if re.fullmatch(r"\d{1,3}([ .,]\d{3})+[.,]\d{1,2}", s):
        return float(re.sub(r"[ .,]", "", s[:-3]) + "." + s[-2:].lstrip(".,"))
    try:
        return float(s.replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def _scale(mult: str | None) -> float:
    m = (mult or "").lower()
    if m.startswith(("milliard", "md", "billion", "bn")):
        return 1e9
    if m.startswith(("million", "m")):
        return 1e6
    if m == "k":
        return 1e3
    return 1.0


def find_amount(text: str) -> tuple[float, str] | None:
    """Premier montant avec monnaie dans le texte : (valeur, code ISO)."""
    m = AMOUNT.search(text)
    if not m:
        return None
    if m.group(1):
        num, mult, cur = m.group(1), m.group(2), m.group(3)
    else:
        cur, num, mult = m.group(4), m.group(5), m.group(6)
    value = parse_number(num)
    if value is None:
        return None
    code = CURRENCIES.get(re.sub(r"\s+", " ", cur.lower()).strip(), CURRENCIES.get(cur.lower().replace(" ", ""), ""))
    return value * _scale(mult), code or "XOF"


_WORDS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9,
          "dix": 10, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six_": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10}
_INT = r"(\d{1,2}|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|one|two|three|four|five|seven|eight|nine|ten)"


def _int(token: str) -> int:
    return int(token) if token.isdigit() else _WORDS.get(token.lower(), 0)


# ------------------------------------------------------------------------- critères (règles) ---
def _window(text: str, pattern: str, width: int = 260) -> list[str]:
    return [text[m.start(): m.start() + width] for m in re.finditer(pattern, text, re.I)]


def extract_requirements(text: str) -> dict:
    """Critères de qualification lus par règles dans l'avis ou le dossier."""
    t = re.sub(r"[ \t ]+", " ", text or "")
    n = normalize(t)
    req: dict = {}

    for chunk in _window(t, r"caution de soumission|garantie de soumission|garantie d.offre|bid security|bid guarantee|bid bond|tender security"):
        pct = re.search(r"(\d+(?:[.,]\d+)?)\s?%", chunk)
        amt = find_amount(chunk)
        if amt and amt[0] >= 1000:
            req["bid_security_amount"], req["bid_security_currency"] = amt
            break
        if pct:
            req["bid_security_pct"] = float(pct.group(1).replace(",", "."))
            break
    if re.search(r"(pas|aucune|sans) (de )?(caution|garantie) de soumission|bid security (is )?not required|no bid security", n):
        req["bid_security_required"] = False
        req.pop("bid_security_amount", None)
        req.pop("bid_security_pct", None)

    for chunk in _window(t, r"chiffre d.affaires|turnover"):
        amt = find_amount(chunk)
        if amt and amt[0] >= 1000:
            req["min_turnover"], req["min_turnover_currency"] = amt
            break

    years_after = r"experience\s+(?:professionnelle\s+|generale\s+)?(?:d.au moins|minimale de|minimum de|of at least|of)\s+"
    m = re.search(_INT + r"\s*(?:\(\d+\)\s*)?(?:ans|annees|years)\s*(?:d.|of\s+)?(?:experience|existence)", n) or \
        re.search(years_after + _INT + r"\s*(?:ans|annees|years)", n)
    if m:
        req["min_years"] = _int(m.group(1))

    m = re.search(r"(?:au moins|minimum de|at least|minimum of)?\s*" + _INT +
                  r"\s*(?:\(\d+\)\s*)?(?:marches|contrats|projets|references|contracts|projects)\s+"
                  r"(?:de nature et de taille )?(?:similaires|analogues|similar|of similar)", n)
    m = m or re.search(_INT + r"\s*(?:\(\d+\)\s*)?(?:similar|comparable)\s+(?:contracts|projects|assignments)", n)
    if m:
        req["min_similar"] = _int(m.group(1))

    if re.search(r"visite (de site|des lieux)[^.]{0,40}obligatoire|mandatory site visit|site visit (is )?mandatory", n):
        req["site_visit"] = True
    m = re.search(r"(?:offres?[^.]{0,40}(?:valables?|validite)|validite des offres|bid validity|bids? shall remain valid)"
                  r"[^.]{0,40}?(\d{2,3})\s*(?:jours|days)", n)
    if m:
        req["offer_validity_days"] = int(m.group(1))
    if re.search(r"(groupement|joint venture|consortium)[^.]{0,30}(autorise|accepte|permitted|allowed)", n):
        req["joint_venture_allowed"] = True
    if re.search(r"marge de preference|preference (nationale|communautaire)|domestic preference", n):
        req["domestic_preference"] = True
    return req


# ------------------------------------------------------------------------------ IA ---
AI_PROMPT = """Tu es analyste des marchés publics. Lis ce dossier d'appel d'offres et renvoie UNIQUEMENT un objet JSON
avec ces clés (null si l'information est absente, ne devine jamais) :
bid_security_amount (nombre), bid_security_currency (code ISO, XOF pour le franc CFA), bid_security_pct (nombre),
bid_security_required (booléen), min_turnover (nombre), min_turnover_currency (code ISO), min_years (entier),
min_similar (entier), site_visit (booléen), offer_validity_days (entier), joint_venture_allowed (booléen),
domestic_preference (booléen), lots (liste de chaînes courtes), key_risks (liste de 3 phrases courtes au plus, en français).

Dossier :
"""

AI_KEYS = {"bid_security_amount": float, "bid_security_currency": str, "bid_security_pct": float,
           "bid_security_required": bool, "min_turnover": float, "min_turnover_currency": str, "min_years": int,
           "min_similar": int, "site_visit": bool, "offer_validity_days": int, "joint_venture_allowed": bool,
           "domestic_preference": bool, "lots": list, "key_risks": list}


def clean_ai(data: dict) -> dict:
    """Ne garde que les clés attendues, avec le bon type : la sortie d'un modèle n'est jamais prise telle quelle."""
    out = {}
    for k, typ in AI_KEYS.items():
        v = data.get(k)
        if v is None:
            continue
        try:
            if typ is bool:
                out[k] = bool(v) if isinstance(v, bool) else str(v).lower() in ("true", "oui", "yes", "1")
            elif typ is list:
                out[k] = [str(x)[:200] for x in v][:10] if isinstance(v, list) else []
            elif typ is str:
                out[k] = str(v).upper()[:3]
            else:
                out[k] = typ(v)
        except (TypeError, ValueError):
            continue
    return out


async def extract_with_ai(text: str) -> dict:
    from .engines.analyzers import _parse_json, resolve_mode

    s = get_settings()
    if resolve_mode() == "rules":
        return {}
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(f"{s.llm_base_url.rstrip('/')}/chat/completions",
                              headers={"Authorization": f"Bearer {s.llm_api_key}"},
                              json={"model": s.llm_model, "temperature": 0, "response_format": {"type": "json_object"},
                                    "messages": [{"role": "user", "content": AI_PROMPT + text[:60_000]}]})
        r.raise_for_status()
        return clean_ai(_parse_json(r.json()["choices"][0]["message"]["content"]))


async def analyse_text(text: str) -> tuple[dict, str]:
    """Règles, complétées par l'IA quand elle est disponible (l'IA n'écrase pas une valeur trouvée par les règles
    sauf si les règles n'ont rien trouvé)."""
    req = extract_requirements(text)
    engine = "rules"
    try:
        ai = await extract_with_ai(text)
    except Exception:  # noqa: BLE001 - l'IA est un complément : en cas d'échec, on garde les règles
        log.exception("lecture du dossier par l'IA impossible")
        ai = {}
    if ai:
        engine = "ai"
        for k, v in ai.items():
            req.setdefault(k, v)
    return req, engine


# ------------------------------------------------------------------------------ PDF ---
def read_pdf(data: bytes) -> tuple[str, int, bool]:
    """Texte d'un PDF : texte natif, sinon reconnaissance optique (dossiers scannés). Renvoie (texte, pages, ocr)."""
    from pypdf import PdfReader

    if not data.startswith(b"%PDF") or len(data) > MAX_PDF:
        raise ValueError("pdf")
    reader = PdfReader(io.BytesIO(data))
    pages = len(reader.pages)
    parts = []
    for page in reader.pages[:300]:
        try:
            parts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - une page illisible n'arrête pas la lecture
            parts.append("")
    text = "\n".join(parts).strip()
    if len(text) >= 80 * max(1, min(pages, 5)):
        return text[:MAX_TEXT], pages, False
    ocr = ocr_pdf(data)
    return (ocr or text)[:MAX_TEXT], pages, bool(ocr)


def ocr_available() -> bool:
    try:
        import pypdfium2  # noqa: F401
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return shutil.which("tesseract") is not None


def ocr_pdf(data: bytes, langs: str = "fra+eng") -> str:
    if not ocr_available():
        return ""
    import pypdfium2 as pdfium
    import pytesseract

    pdf = pdfium.PdfDocument(data)
    out = []
    for i in range(min(len(pdf), MAX_OCR_PAGES)):
        page = pdf[i]
        out.append(pytesseract.image_to_string(page.render(scale=ocr_scale(*page.get_size())).to_pil(), lang=langs,
                                               timeout=60))
    return "\n".join(out).strip()


MAX_OCR_SIDE = 3500  # pixels : assez pour lire un A4 à 300 ppp, sans laisser une page géante épuiser la mémoire


def ocr_scale(width_pt: float, height_pt: float) -> float:
    """Échelle de rendu : ×2 pour une page normale, réduite pour qu'aucun côté ne dépasse MAX_OCR_SIDE pixels."""
    longest = max(width_pt, height_pt, 1.0)
    return min(2.0, MAX_OCR_SIDE / longest)


# ------------------------------------------------------------------------------ verdict ---
@dataclass
class Criterion:
    code: str
    status: str  # ok | warn | fail | unknown
    params: dict = field(default_factory=dict)


@dataclass
class Verdict:
    decision: str  # go | a_etudier | no_go
    score: int
    criteria: list[Criterion]
    requirements: dict
    engine: str = "rules"
    from_dossier: bool = False


def tender_requirements(tender) -> dict:
    """Critères lus dans l'avis (mis en cache sur l'appel d'offres)."""
    if tender.requirements is None:
        tender.requirements = extract_requirements(f"{tender.title}\n{tender.raw_text or ''}\n{tender.summary or ''}")
    return tender.requirements


def _in(amount: float | None, src: str, dst: str) -> float | None:
    if amount is None:
        return None
    if not src or src == dst:
        return amount
    return convert(amount, src, dst)


def evaluate(company, tender, requirements: dict, vault_statuses=None, days_left: int | None = None) -> Verdict:
    crit: list[Criterion] = []
    cur = company.currency or "XOF"

    # 1. Éligibilité
    foreign = tender.country != company.country
    if foreign and tender.international is False:
        crit.append(Criterion("eligibility", "fail"))
    elif foreign and tender.international is None:
        crit.append(Criterion("eligibility", "warn"))
    else:
        crit.append(Criterion("eligibility", "ok"))

    # 2. Délai de préparation
    if days_left is None:
        crit.append(Criterion("deadline", "unknown"))
    elif days_left < 0:
        crit.append(Criterion("deadline", "fail", {"n": days_left}))
    elif days_left < 7:
        crit.append(Criterion("deadline", "warn", {"n": days_left}))
    else:
        crit.append(Criterion("deadline", "ok", {"n": days_left}))

    # 3. Chiffre d'affaires minimum
    need = requirements.get("min_turnover")
    if need:
        need_local = _in(need, requirements.get("min_turnover_currency", ""), cur)
        have = company.annual_turnover
        if have is None or need_local is None:
            crit.append(Criterion("turnover", "unknown", {"need": need, "cur": requirements.get("min_turnover_currency", cur)}))
        else:
            crit.append(Criterion("turnover", "ok" if have >= need_local else "fail",
                                  {"need": round(need_local), "have": round(have), "cur": cur}))

    # 4. Expérience
    if requirements.get("min_years"):
        have = company.years_in_business
        status = "unknown" if have is None else ("ok" if have >= requirements["min_years"] else "fail")
        crit.append(Criterion("years", status, {"need": requirements["min_years"], "have": have}))

    # 5. Marchés similaires
    if requirements.get("min_similar"):
        have = company.similar_contracts
        status = "unknown" if have is None else ("ok" if have >= requirements["min_similar"] else "fail")
        crit.append(Criterion("similar", status, {"need": requirements["min_similar"], "have": have}))

    # 6. Montant du marché et capacité
    amount = _in(tender.amount, tender.currency, cur)
    if amount:
        if company.max_amount and amount > company.max_amount:
            crit.append(Criterion("size", "warn", {"amount": round(amount), "cur": cur}))
        elif company.annual_turnover and amount > 2 * company.annual_turnover:
            crit.append(Criterion("size", "warn", {"amount": round(amount), "cur": cur}))

    # 7. Caution de soumission
    if requirements.get("bid_security_required") is False:
        crit.append(Criterion("bid_security", "ok", {"none": True}))
    elif requirements.get("bid_security_amount"):
        crit.append(Criterion("bid_security", "warn", {"amount": round(requirements["bid_security_amount"]),
                                                        "cur": requirements.get("bid_security_currency", cur)}))
    elif requirements.get("bid_security_pct"):
        crit.append(Criterion("bid_security", "warn", {"pct": requirements["bid_security_pct"]}))

    # 8. Pièces administratives (coffre-fort)
    if vault_statuses:
        bad = [s for s in vault_statuses if s.state in ("expire", "expire_avant")]
        missing = [s for s in vault_statuses if s.state == "manquant"]
        ready = [s for s in vault_statuses if s.state in ("pret", "bientot")]
        status = "warn" if bad or missing else "ok"
        crit.append(Criterion("documents", status, {"ready": len(ready), "missing": len(missing), "expired": len(bad)}))

    # 9. Visite de site obligatoire
    if requirements.get("site_visit"):
        crit.append(Criterion("site_visit", "warn"))

    fails = sum(c.status == "fail" for c in crit)
    warns = sum(c.status == "warn" for c in crit)
    unknown = sum(c.status == "unknown" for c in crit)
    decision = "no_go" if fails else ("a_etudier" if warns >= 3 or unknown >= 2 else "go")
    score = max(0, 100 - 45 * fails - 12 * warns - 6 * unknown)
    return Verdict(decision, score, crit, requirements)


def days_until(deadline: datetime | None) -> int | None:
    if deadline is None:
        return None
    d = deadline.replace(tzinfo=deadline.tzinfo or UTC)
    return (d.date() - datetime.now(UTC).date()).days


def summary_json(v: Verdict) -> str:
    return json.dumps({"decision": v.decision, "score": v.score,
                       "criteria": [{"code": c.code, "status": c.status, **c.params} for c in v.criteria]},
                      ensure_ascii=False)


def _fmt(v) -> str:
    if isinstance(v, (int, float)):
        return f"{v:,.0f}".replace(",", " ") if abs(v) >= 1000 else (f"{v:g}")
    return str(v) if v is not None else "?"


def criterion_text(c: Criterion, lang: str) -> str:
    from .i18n import translator

    t = translator(lang)
    params = {k: ("FCFA" if k == "cur" and v in ("XOF", "XAF") else _fmt(v)) for k, v in c.params.items()}
    if c.code == "bid_security":
        key = "gng_bid_security_none" if c.params.get("none") else (
            "gng_bid_security_pct" if "pct" in c.params else "gng_bid_security_amount")
        return t(key, **params)
    return t(f"gng_{c.code}_{c.status}", **params)
