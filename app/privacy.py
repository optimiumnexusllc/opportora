"""Données personnelles : durées de conservation appliquées chaque nuit, et export des données d'une entreprise
(droit d'accès et de portabilité). Les durées affichées dans la politique de confidentialité viennent d'ici."""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from .models import (
    AuditLog,
    BondRequest,
    CompanyDocument,
    ConsortiumMember,
    ConsortiumMessage,
    DeviceToken,
    Draft,
    Match,
    PartnerRequest,
    Payment,
    PlanMatch,
    RefreshToken,
    RevokedSession,
    TenderDossier,
    User,
    WaMessage,
)

log = logging.getLogger("opportora.privacy")

# Durées de conservation (jours), reprises dans la politique de confidentialité
RETENTION = {
    "audit": 365,  # journal de sécurité (connexions, téléchargements, actions sensibles)
    "whatsapp": 180,  # échanges avec l'assistant WhatsApp
    "refresh_expired": 30,  # jetons de connexion mobile expirés ou révoqués
}


def purge(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Supprime ce qui a dépassé sa durée de conservation. Appelée chaque nuit par le planificateur."""
    now = now or datetime.now(UTC)
    out = {
        "audit": db.execute(delete(AuditLog).where(AuditLog.at < now - timedelta(days=RETENTION["audit"]))).rowcount,
        "whatsapp": db.execute(delete(WaMessage).where(
            WaMessage.created_at < now - timedelta(days=RETENTION["whatsapp"]))).rowcount,
        "refresh": db.execute(delete(RefreshToken).where(
            RefreshToken.expires_at < now - timedelta(days=RETENTION["refresh_expired"]))).rowcount,
        "sessions": db.execute(delete(RevokedSession).where(RevokedSession.expires_at < now)).rowcount,
    }
    db.commit()
    log.info("Purge des données arrivées à échéance : %s", out)
    return out


def _dt(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _row(obj, fields: tuple[str, ...]) -> dict:
    return {f: _dt(getattr(obj, f)) for f in fields}


def export_company(db: Session, user: User) -> dict:
    """Toutes les données de l'entreprise de l'utilisateur, dans un format structuré et lisible (JSON).
    Les fichiers du coffre-fort restent téléchargeables un par un depuis le coffre-fort."""
    c = user.company
    cid = c.id
    company_fields = ("name", "country", "rccm", "currency", "language", "sectors", "keywords", "excluded_keywords",
                      "target_countries", "min_amount", "max_amount", "scope", "open_to_partnership", "partnership_offer",
                      "website", "annual_turnover", "years_in_business", "similar_contracts", "staff_count",
                      "notify_email", "notify_whatsapp", "notify_telegram_chat", "accepted_terms_at", "created_at")
    users = db.scalars(select(User).where(User.company_id == cid)).all()
    return {
        "format": "opportora-export-1",
        "exported_at": datetime.now(UTC).isoformat(),
        "exported_by": user.email,
        "company": _row(c, company_fields),
        "subscription": _row(c.subscription, ("plan", "status", "current_period_end")) if c.subscription else None,
        "users": [_row(u, ("email", "full_name", "totp_enabled", "last_login_at", "password_changed_at")) for u in users],
        "followed_tenders": [
            {"tender": m.tender.title, "reference": m.tender.reference, "country": m.tender.country,
             "deadline": _dt(m.tender.deadline), "url": m.tender.url, "score": m.score, "status": m.status,
             "checklist_done": m.checklist_done, "created_at": _dt(m.created_at)}
            for m in db.scalars(select(Match).where(Match.company_id == cid))],
        "vault_documents": [_row(d, ("kind", "title", "filename", "mime", "size", "sha256", "issued_at", "expires_at",
                                     "created_at"))
                            for d in db.scalars(select(CompanyDocument).where(CompanyDocument.company_id == cid))],
        "tender_dossiers": [{"tender_id": d.tender_id, "filename": d.filename, "pages": d.pages, "ocr": d.ocr,
                             "requirements": d.requirements, "engine": d.engine, "created_at": _dt(d.created_at)}
                            for d in db.scalars(select(TenderDossier).where(TenderDossier.company_id == cid))],
        "drafts": [_row(d, ("tender_id", "kind", "fields", "body", "engine", "updated_at"))
                   for d in db.scalars(select(Draft).where(Draft.company_id == cid))],
        "planned_alerts": [{"plan": m.plan.title, "buyer": m.plan.buyer, "status": m.status, "created_at": _dt(m.created_at)}
                           for m in db.scalars(select(PlanMatch).where(PlanMatch.company_id == cid))],
        "bond_requests": [_row(b, ("tender_id", "amount", "currency", "validity_days", "status", "message", "quote_fee",
                                   "quote_conditions", "created_at")) | {"provider": b.provider.name}
                          for b in db.scalars(select(BondRequest).where(BondRequest.company_id == cid))],
        "partner_requests": [_row(r, ("from_company_id", "to_company_id", "tender_id", "message", "status", "created_at"))
                             for r in db.scalars(select(PartnerRequest).where(or_(
                                 PartnerRequest.from_company_id == cid, PartnerRequest.to_company_id == cid)))],
        "consortia": [{"consortium_id": m.consortium_id, "role": m.role, "share_pct": m.share_pct, "joined_at": _dt(m.joined_at)}
                      for m in db.scalars(select(ConsortiumMember).where(ConsortiumMember.company_id == cid))],
        "consortium_messages_sent": [_row(m, ("consortium_id", "text", "created_at"))
                                     for m in db.scalars(select(ConsortiumMessage).where(ConsortiumMessage.company_id == cid))],
        "payments": [_row(p, ("transaction_id", "plan", "amount", "currency", "provider", "status", "created_at"))
                     for p in db.scalars(select(Payment).where(Payment.company_id == cid))],
        "whatsapp_messages": [_row(m, ("direction", "kind", "text", "created_at"))
                              for m in db.scalars(select(WaMessage).where(WaMessage.company_id == cid))],
        "mobile_devices": [_row(d, ("platform", "created_at")) for d in db.scalars(
            select(DeviceToken).where(DeviceToken.user_id.in_([u.id for u in users])))],
        "security_log": [_row(a, ("at", "action", "ip", "target")) for a in db.scalars(
            select(AuditLog).where(AuditLog.company_id == cid).order_by(AuditLog.at.desc()).limit(2000))],
        "retention_days": RETENTION,
    }
