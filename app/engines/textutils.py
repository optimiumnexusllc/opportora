"""Extraction de dates, montants et pièces à fournir dans les textes d'avis francophones."""
from __future__ import annotations

import re
from datetime import UTC, datetime

from .base import normalize

MONTHS = {
    # français
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
    # anglais
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    # portugais
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
    "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}

_DATE_NUM = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
_DATE_TXT = re.compile(r"\b(\d{1,2})(?:er|st|nd|rd|th)?\s+(?:de\s+)?(" + "|".join(MONTHS) + r"),?\s+(?:de\s+)?(\d{4})\b")
_DATE_EN = re.compile(r"\b(" + "|".join(list(MONTHS)[12:24]) + r")\s+(\d{1,2}),?\s+(\d{4})\b")
_DEADLINE_HINT = re.compile(
    r"(date limite|au plus tard|remise des offres|depot des offres|ouverture des plis|avant le|deadline|"
    r"closing date|closing time|submission date|bids? (must|shall|should) be (delivered|submitted)|not later than|"
    r"prazo|data limite|entrega das propostas)"
)
_NUM = r"(?P<num>\d{1,3}(?:[ .,]\d{3})+|\d{4,})(?:[.,]\d{1,2}(?!\d))?"
_CUR_AFTER = {
    "CFA": r"f\s?cfa|francs? cfa|cfa francs?|fcfa", "XOF": "xof", "XAF": "xaf", "USD": r"usd|us\$|dollars?",
    "EUR": r"eur|euros?", "NGN": r"ngn|naira", "GHS": r"ghs|cedis?", "KES": r"kes|kenya shillings?",
    "ZAR": r"zar|rand", "MAD": r"mad|dirhams?|dh", "TND": r"tnd|dinars? tunisiens?", "DZD": r"dzd|dinars? algeriens?",
    "EGP": r"egp|egyptian pounds?", "ETB": r"etb|birr", "TZS": r"tzs|tanzanian shillings?", "UGX": r"ugx|uganda shillings?",
    "RWF": r"rwf|francs? rwandais|rwandan francs?", "CDF": r"cdf|francs? congolais", "GNF": r"gnf|francs? guineens?",
    "MGA": r"mga|ariary", "AOA": r"aoa|kwanzas?", "MZN": r"mzn|meticais|meticals?", "ZMW": r"zmw|kwacha",
}
_CUR_BEFORE = {"USD": r"us\$|usd|\$", "EUR": r"eur", "NGN": r"ngn|naira", "KES": r"kshs?\.?|kes", "ZAR": r"zar|r(?=\s?\d)",
               "GHS": r"ghs|gh c", "EGP": r"egp"}
_AMOUNT = re.compile(_NUM + r"\s*\)?\s*(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _CUR_AFTER.items()) + r")\b")
_AMOUNT_BEFORE = re.compile(r"(?<![a-z])(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _CUR_BEFORE.items()) + r")\s?" + _NUM)
_SYMBOLS = {"€": " eur ", "₦": " ngn ", "₵": " c ", "£": " gbp "}


def _dates(text: str) -> list[tuple[int, datetime]]:
    found = []
    for m in _DATE_NUM.finditer(text):
        d, mo, y = map(int, m.groups())
        try:
            found.append((m.start(), datetime(y, mo, d, tzinfo=UTC)))
        except ValueError:
            pass
    for m in _DATE_TXT.finditer(text):
        d, mo, y = int(m.group(1)), MONTHS[m.group(2)], int(m.group(3))
        try:
            found.append((m.start(), datetime(y, mo, d, tzinfo=UTC)))
        except ValueError:
            pass
    for m in _DATE_EN.finditer(text):
        mo, d, y = MONTHS[m.group(1)], int(m.group(2)), int(m.group(3))
        try:
            found.append((m.start(), datetime(y, mo, d, tzinfo=UTC)))
        except ValueError:
            pass
    return sorted(found)


def extract_deadline(text: str) -> datetime | None:
    """Date la plus proche d'une mention « date limite / remise des offres »."""
    t = normalize(text)
    dates = _dates(t)
    if not dates:
        return None
    hints = [m.start() for m in _DEADLINE_HINT.finditer(t)]
    if hints:
        best = min(dates, key=lambda d: min(abs(d[0] - h) if d[0] >= h else 10_000 + h - d[0] for h in hints))
        return end_of_day(best[1])
    return end_of_day(max(d[1] for d in dates))


def end_of_day(d: datetime) -> datetime:
    """Une date limite sans heure vaut jusqu'à la fin du jour : sinon le marché paraît expiré dès 00:00 UTC."""
    return d.replace(hour=23, minute=59, second=59, microsecond=0)


def extract_published(text: str) -> datetime | None:
    dates = _dates(normalize(text))
    return dates[0][1] if dates else None


def extract_money(text: str, country_currency: str = "") -> tuple[float | None, str]:
    """Plus grand montant trouvé et sa monnaie (FCFA → XOF ou XAF selon le pays)."""
    for sym, word in _SYMBOLS.items():
        text = (text or "").replace(sym, word)
    t = normalize(text)
    best: tuple[float, str] | None = None
    for regex in (_AMOUNT, _AMOUNT_BEFORE):
        for m in regex.finditer(t):
            digits = re.sub(r"\D", "", m.group("num"))
            cur = next((k for k, v in m.groupdict().items() if v and k != "num"), "")
            if not digits:
                continue
            if cur == "CFA":
                cur = country_currency if country_currency in ("XOF", "XAF") else "XOF"
            if best is None or float(digits) > best[0]:
                best = (float(digits), cur)
    return (best[0], best[1]) if best else (None, "")


def extract_amount(text: str) -> float | None:
    return extract_money(text)[0]


# Pièces habituellement exigées dans les dossiers d'appel d'offres africains.
# (motif recherché dans le texte normalisé — français, anglais, portugais —, libellé FR, libellé EN)
PIECES = [
    (r"caution(nement)? de soumission|garantie de soumission|bid (security|bond)|tender security|garantia provisoria",
     "Caution / garantie de soumission (banque ou organisme agréé)", "Bid security / bid bond (approved bank or insurer)"),
    (r"lettre de soumission|soumission dument|bid submission (form|letter)|form of (bid|tender)|letter of bid|carta de apresentacao",
     "Lettre de soumission signée", "Signed bid submission form"),
    (r"rccm|registre du commerce|certificate of (incorporation|registration)|business registration|cac certificate|certidao comercial",
     "Extrait du Registre du Commerce (RCCM) / certificat d'immatriculation", "Certificate of incorporation / business registration"),
    (r"\bniu\b|identifiant unique|\bncc\b|compte contribuable|\bninea\b|\bifu\b|\bnif\b|\btin\b|\bkra pin\b|tax identification",
     "Identifiant fiscal (NIU / NCC / NINEA / IFU / NIF)", "Tax identification number (TIN / PIN / NIF)"),
    (r"attestation de regularite fiscale|non redevance|situation fiscale|quitus fiscal|tax (clearance|compliance)|certidao de quitacao fiscal",
     "Attestation de régularité fiscale", "Tax clearance / tax compliance certificate"),
    (r"cnps|securite sociale|caisse nationale de prevoyance|ipres|cnss|pension (compliance|clearance)|\bnssf\b|\bssnit\b|social security|seguranca social|\binss\b",
     "Attestation de sécurité sociale (CNPS / CNSS / IPRES)", "Social security / pension compliance certificate"),
    (r"non faillite|non-faillite|liquidation judiciaire|not (bankrupt|insolvent)|insolvency",
     "Attestation de non-faillite", "Declaration / certificate of non-bankruptcy"),
    (r"non exclusion|non-exclusion|interdiction de soumissionner|debarment|debarred|ineligib",
     "Attestation de non-exclusion des marchés publics", "Declaration of non-debarment"),
    (r"capacite financiere|chiffre d.affaires|etats financiers|bilans?|audited (accounts|financial statements)|annual turnover|financial capacity|bank statement",
     "Preuve de capacité financière (bilans, chiffre d'affaires, attestation bancaire)", "Financial capacity (audited accounts, turnover, bank reference)"),
    (r"references? (techniques|similaires)|marches similaires|experience|similar (contracts|assignments)|past performance",
     "Références de marchés similaires (PV de réception, attestations de bonne fin)", "References for similar contracts (completion certificates)"),
    (r"personnel cle|\bcv\b|curriculum|key (staff|personnel|experts)",
     "CV et diplômes du personnel clé", "CVs and qualifications of key staff"),
    (r"materiel|equipements? (de l.entreprise|disponibles)|list of equipment|equipment (schedule|available)",
     "Liste du matériel / équipements disponibles", "List of available equipment"),
    (r"quittance|achat du dao|frais de dossier|non.refundable fee|tender document fee|purchase of (bidding|tender) documents?",
     "Quittance d'achat du DAO", "Receipt for purchase of tender documents"),
    (r"bordereau des prix|\bbpu\b|price schedule|schedule of prices|bill of quantities|\bboq\b",
     "Bordereau des prix unitaires (BPU)", "Price schedule / bill of quantities"),
    (r"devis quantitatif|\bdqe\b|detail estimatif",
     "Devis quantitatif et estimatif (DQE)", "Detailed cost estimate"),
    (r"offre technique|proposition technique|methodologie|technical (proposal|offer)|methodology|work plan",
     "Offre technique / méthodologie", "Technical proposal / methodology"),
    (r"planning|calendrier d.execution|delai d.execution|implementation schedule|delivery schedule",
     "Planning d'exécution", "Implementation / delivery schedule"),
    (r"pouvoir|procuration|habilitation|power of attorney|written authori[sz]ation",
     "Pouvoir du signataire", "Power of attorney of the signatory"),
    (r"agrement|licen[cs]e (professionnelle|category)|\bcidb\b|\bnca\b|registration with (the )?(board|authority)",
     "Agrément / licence professionnelle du secteur", "Sector licence / contractor registration (e.g. CIDB, NCA)"),
    (r"bbbee|b-bbee|broad.based black", "Certificat B-BBEE (Afrique du Sud)", "B-BBEE certificate"),
    (r"\bcsd\b|central supplier database", "Inscription à la Central Supplier Database (Afrique du Sud)", "Central Supplier Database (CSD) registration"),
    (r"local content|contenu local|preference.*(local|national)", "Justificatifs de contenu local / préférence nationale", "Local content / national preference documents"),
    (r"soumission (se fera )?(exclusivement )?en ligne|coleps|e-?procurement|e-?gp|submitted (electronically|online)|plateforme.*en ligne",
     "Compte sur la plateforme de soumission en ligne", "Account on the e-procurement platform"),
]

BASE_KEYS = [1, 2, 4, 5, 0, 15, 13]  # pièces quasi universelles quand l'avis est trop court


def extract_checklist(text: str, lang: str = "fr") -> list[str]:
    col = 2 if lang == "en" else 1
    t = normalize(text)
    found = [i for i, (pattern, *_l) in enumerate(PIECES) if re.search(pattern, t)]
    if len(found) < 3:
        found = list(dict.fromkeys(BASE_KEYS + found))
    return [PIECES[i][col] for i in found]
