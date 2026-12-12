"""Coffre-fort des pièces administratives.

L'entreprise dépose une fois ses attestations, registres et références. Opportora :
- reconnaît dans chaque check-list les pièces déjà disponibles ;
- signale celles qui sont expirées, ou qui expireront avant la date limite de dépôt ;
- prévient avant l'expiration (les attestations fiscales et sociales ne valent souvent que trois mois).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .engines.base import normalize
from .models import Company, CompanyDocument
from .security import decrypt_bytes, encrypt_bytes

MAX_FILE = 10 * 1024 * 1024
MAX_DOCS = 80
ALLOWED = {b"%PDF": "application/pdf", b"\xff\xd8\xff": "image/jpeg", b"\x89PNG": "image/png"}
EXPIRY_WARNING_DAYS = 15

# code : (libellé FR, libellé EN, validité usuelle en jours ou None, expressions reconnues dans les check-lists)
DOC_KINDS: dict[str, tuple[str, str, int | None, tuple[str, ...]]] = {
    "attestation_fiscale": ("Attestation de régularité fiscale", "Tax clearance certificate", 90,
                            ("regularite fiscale", "attestation fiscale", "quitus fiscal", "situation fiscale",
                             "tax clearance", "tax compliance", "impots")),
    "attestation_sociale": ("Attestation de sécurité sociale (CNSS, CNPS, IPRES…)", "Social security certificate", 90,
                            ("cnss", "cnps", "ipres", "inps", "securite sociale", "caisse nationale", "prevoyance sociale",
                             "social security", "pension fund", "nssf")),
    "registre_commerce": ("Registre du commerce (RCCM)", "Business registration (RCCM)", None,
                          ("registre du commerce", "rccm", "registre de commerce", "certificate of incorporation",
                           "business registration", "company registration", "trade register")),
    "identifiant_fiscal": ("Identifiant fiscal (NIF, IFU, NCC)", "Tax identification number", None,
                           ("ifu", "nif", "ncc", "identification fiscale", "identifiant fiscal", "compte contribuable",
                            "tax identification", "tin certificate")),
    "non_faillite": ("Attestation de non-faillite", "Certificate of non-bankruptcy", 90,
                     ("non faillite", "non-faillite", "liquidation judiciaire", "redressement judiciaire", "bankruptcy",
                      "insolvency")),
    "attestation_bancaire": ("Attestation bancaire de capacité financière", "Bank reference / financial capacity", 90,
                             ("attestation bancaire", "capacite financiere", "ligne de credit", "bank reference",
                              "bank statement", "line of credit", "financial capacity")),
    "etats_financiers": ("États financiers certifiés", "Audited financial statements", 365,
                         ("etats financiers", "bilans", "bilan", "comptes annuels", "chiffre d'affaires",
                          "financial statements", "audited accounts", "annual turnover")),
    "inspection_travail": ("Attestation de l'inspection du travail", "Labour inspection certificate", 90,
                           ("inspection du travail", "direction du travail", "labour inspection")),
    "statuts": ("Statuts de la société", "Articles of association", None,
                ("statuts", "articles of association", "memorandum")),
    "pouvoir": ("Pouvoir du signataire", "Power of attorney", None,
                ("pouvoir", "procuration", "habilitation du signataire", "power of attorney", "authorization to sign")),
    "references": ("Attestations de bonne exécution", "Completion certificates / references", None,
                   ("bonne execution", "marches similaires", "references", "proces-verbaux de reception",
                    "similar contracts", "completion certificate", "past performance")),
    "cv_personnel": ("CV et diplômes du personnel clé", "Key staff CVs and diplomas", None,
                     ("personnel cle", "curriculum", " cv ", "cv du", "diplomes", "key personnel", "key staff")),
    "agrement": ("Agrément ou licence professionnelle", "Professional licence / accreditation", 365,
                 ("agrement", "licence", "license", "accreditation", "certificat de classification")),
    "assurance": ("Attestation d'assurance", "Insurance certificate", 365,
                  ("assurance", "insurance", "responsabilite civile")),
    "certification": ("Certification (ISO…)", "Certification (ISO…)", 1095, ("iso 9001", "iso 14001", "iso ", "certification")),
    "autre": ("Autre document", "Other document", None, ()),
}


def kind_label(kind: str, lang: str = "fr") -> str:
    k = DOC_KINDS.get(kind)
    return (k[1] if lang == "en" else k[0]) if k else kind


def detect_kind(text: str) -> str | None:
    """Pièce du coffre-fort correspondant à une ligne de check-list (ou None)."""
    t = f" {normalize(text)} "
    best, best_len = None, 0
    for code, (_fr, _en, _days, patterns) in DOC_KINDS.items():
        for p in patterns:
            n = normalize(p) if p.strip() else p
            needle = f" {n} " if len(n) <= 4 else n
            if needle and needle in t and len(n) > best_len:
                best, best_len = code, len(n)
    return best


def sniff(data: bytes) -> str | None:
    for magic, mime in ALLOWED.items():
        if data.startswith(magic):
            return mime
    return None


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=d.tzinfo or UTC) if d else None


def default_expiry(kind: str, issued: datetime | None) -> datetime | None:
    days = DOC_KINDS.get(kind, ("", "", None, ()))[2]
    return _aware(issued) + timedelta(days=days) if issued and days else None


def add_document(db: Session, company: Company, kind: str, filename: str, data: bytes, issued_at: datetime | None = None,
                 expires_at: datetime | None = None, title: str = "", user_id: int | None = None) -> CompanyDocument:
    if kind not in DOC_KINDS:
        raise ValueError("kind")
    if not data or len(data) > MAX_FILE:
        raise ValueError("size")
    mime = sniff(data)
    if not mime:
        raise ValueError("type")  # seuls PDF, JPEG et PNG, reconnus par leur contenu et non par leur nom
    count = db.query(CompanyDocument).filter(CompanyDocument.company_id == company.id).count()
    if count >= MAX_DOCS:
        raise ValueError("full")
    safe_name = re.sub(r"[^\w.\- ]", "_", filename or "document")[:150]
    doc = CompanyDocument(company_id=company.id, kind=kind, title=title.strip()[:200] or kind_label(kind, company.language),
                          filename=safe_name, mime=mime, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                          data_enc=encrypt_bytes(data), issued_at=_aware(issued_at),
                          expires_at=_aware(expires_at) or default_expiry(kind, issued_at), uploaded_by=user_id)
    db.add(doc)
    db.commit()
    return doc


def read_document(doc: CompanyDocument) -> bytes:
    return decrypt_bytes(doc.data_enc)


def documents(db: Session, company_id: int) -> list[CompanyDocument]:
    return list(db.scalars(select(CompanyDocument).where(CompanyDocument.company_id == company_id)
                           .order_by(CompanyDocument.kind, CompanyDocument.expires_at.desc())))


def doc_state(doc: CompanyDocument, at: datetime | None = None) -> str:
    """valide | bientot (expire sous 15 jours) | expire."""
    exp = _aware(doc.expires_at)
    if not exp:
        return "valide"
    at = _aware(at) or datetime.now(UTC)
    if exp < datetime.now(UTC):
        return "expire"
    if exp < at:
        return "expire_avant"  # valide aujourd'hui mais pas à la date limite
    if exp < datetime.now(UTC) + timedelta(days=EXPIRY_WARNING_DAYS):
        return "bientot"
    return "valide"


@dataclass
class ItemStatus:
    index: int
    text: str
    kind: str | None
    doc: CompanyDocument | None
    state: str  # pret | expire | expire_avant | bientot | manquant | hors_coffre


def best_document(docs: list[CompanyDocument], kind: str, deadline: datetime | None) -> CompanyDocument | None:
    """Le document du bon type qui reste valide le plus longtemps."""
    candidates = [d for d in docs if d.kind == kind]
    if not candidates:
        return None
    return max(candidates, key=lambda d: _aware(d.expires_at) or datetime.max.replace(tzinfo=UTC))


def checklist_status(docs: list[CompanyDocument], items: list[str], deadline: datetime | None) -> list[ItemStatus]:
    out = []
    for i, text in enumerate(items):
        kind = detect_kind(text)
        if not kind:
            out.append(ItemStatus(i, text, None, None, "hors_coffre"))
            continue
        doc = best_document(docs, kind, deadline)
        if not doc:
            out.append(ItemStatus(i, text, kind, None, "manquant"))
            continue
        st = doc_state(doc, deadline)
        out.append(ItemStatus(i, text, kind, doc, "pret" if st == "valide" else st))
    return out


def ready_indexes(statuses: list[ItemStatus]) -> set[int]:
    return {s.index for s in statuses if s.state in ("pret", "bientot")}


def expiring(db: Session, days: int = EXPIRY_WARNING_DAYS) -> list[CompanyDocument]:
    now = datetime.now(UTC)
    return list(db.scalars(select(CompanyDocument).where(
        CompanyDocument.expires_at.is_not(None), CompanyDocument.reminded_at.is_(None),
        CompanyDocument.expires_at <= now + timedelta(days=days))))
