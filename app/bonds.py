"""Caution de soumission : calcul du montant exigé, banques et assureurs partenaires, demandes de cotation.

Le parcours : le montant est lu dans le dossier (montant fixe ou pourcentage de l'offre) ; Opportora propose
les partenaires qui couvrent le pays et ce montant, avec une estimation des frais ; l'entreprise demande une
cotation ; le partenaire répond par un lien sécurisé, sans compte ; l'entreprise accepte ; la plateforme
enregistre sa commission d'apport.
"""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .fx import convert, to_usd
from .models import BondProvider, BondRequest, Company, Tender

TOKEN_DAYS = 30
STATUSES = ("envoyee", "cotee", "acceptee", "emise", "refusee", "annulee")
BANK_MARGIN_DAYS = 28  # usage courant : la caution court 28 jours au-delà de la validité des offres


@dataclass
class BondNeed:
    amount: float | None  # montant de la caution, dans la monnaie indiquée
    currency: str
    pct: float | None  # pourcentage de l'offre quand le dossier l'exprime ainsi
    validity_days: int
    source: str  # dossier | avis | estimation | aucune


def need_for(tender: Tender, requirements: dict, company: Company, bid_amount: float | None = None) -> BondNeed:
    validity = int(requirements.get("offer_validity_days") or 90) + BANK_MARGIN_DAYS
    if requirements.get("bid_security_required") is False:
        return BondNeed(None, "", None, validity, "aucune")
    if requirements.get("bid_security_amount"):
        return BondNeed(float(requirements["bid_security_amount"]), requirements.get("bid_security_currency") or
                        tender.currency or company.currency, None, validity, "dossier")
    pct = requirements.get("bid_security_pct")
    base = bid_amount or tender.amount
    if pct and base:
        return BondNeed(round(base * pct / 100), tender.currency or company.currency, pct, validity, "dossier")
    if base:  # usage : 1 à 3 % du montant ; on retient 2 % comme ordre de grandeur, signalé comme estimation
        return BondNeed(round(base * 0.02), tender.currency or company.currency, 2.0, validity, "estimation")
    return BondNeed(None, tender.currency or company.currency, pct, validity, "aucune")


def estimate_fee(p: BondProvider, amount: float, currency: str, days: int) -> float | None:
    """Frais indicatifs : taux annuel au prorata de la durée, avec un minimum."""
    fee = amount * (p.fee_pct or 0) / 100 * max(days, 30) / 365
    min_local = convert(p.min_fee_usd, "USD", currency) if p.min_fee_usd else 0
    return round(max(fee, min_local or 0))


def providers_for(db: Session, company: Company, country: str, amount: float | None, currency: str) -> list[BondProvider]:
    usd = to_usd(amount, currency) if amount else None
    q = select(BondProvider).where(BondProvider.active.is_(True),
                                   or_(BondProvider.brand_id.is_(None), BondProvider.brand_id == company.brand_id))
    out = []
    for p in db.scalars(q):
        if p.countries and country not in p.countries:
            continue
        if usd is not None and ((p.min_amount_usd and usd < p.min_amount_usd) or (p.max_amount_usd and usd > p.max_amount_usd)):
            continue
        out.append(p)
    # partenaires de la marque d'abord, puis les moins chers
    return sorted(out, key=lambda p: (p.brand_id is None, p.fee_pct, p.processing_days))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_request(db: Session, company: Company, tender: Tender, provider: BondProvider, amount: float, currency: str,
                   validity_days: int, message: str = "") -> tuple[BondRequest, str]:
    token = secrets.token_urlsafe(32)
    req = BondRequest(company_id=company.id, tender_id=tender.id, provider_id=provider.id, amount=amount, currency=currency,
                      validity_days=validity_days, message=message.strip()[:2000], token_hash=_hash(token),
                      token_expires_at=datetime.now(UTC) + timedelta(days=TOKEN_DAYS), status="envoyee")
    db.add(req)
    db.commit()
    return req, token


def by_token(db: Session, token: str) -> BondRequest | None:
    if not token or len(token) > 100:
        return None
    req = db.scalar(select(BondRequest).where(BondRequest.token_hash == _hash(token)))
    if req is None or req.token_expires_at.replace(tzinfo=req.token_expires_at.tzinfo or UTC) < datetime.now(UTC):
        return None
    return req


def provider_reply(db: Session, req: BondRequest, action: str, fee: float | None = None, conditions: str = "") -> None:
    if action == "quote" and req.status in ("envoyee", "cotee") and fee is not None and fee >= 0:
        req.status, req.quote_fee, req.quote_conditions = "cotee", fee, conditions.strip()[:2000]
    elif action == "decline" and req.status in ("envoyee", "cotee"):
        req.status = "refusee"
    elif action == "issued" and req.status == "acceptee":
        req.status = "emise"
    else:
        raise ValueError("transition")
    req.updated_at = datetime.now(UTC)
    db.commit()


def accept(db: Session, req: BondRequest) -> None:
    if req.status != "cotee":
        raise ValueError("transition")
    req.status = "acceptee"
    req.commission_amount = round((req.quote_fee or 0) * (req.provider.commission_pct or 0) / 100, 2)
    req.updated_at = datetime.now(UTC)
    db.commit()
