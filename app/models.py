"""Modèle de données multi-entreprises (multi-tenant)."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from .db import Base


def now() -> datetime:
    return datetime.now(UTC)


class Brand(Base):
    """Marque blanche : une instance de la plateforme aux couleurs d'un partenaire (chambre de commerce,
    banque, cabinet, association professionnelle…), sur son propre domaine. La marque par défaut est Opportora."""

    __tablename__ = "brands"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | suspended
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # validé par branding.BrandConfig
    version: Mapped[int] = mapped_column(Integer, default=1)  # change à chaque modification (cache des feuilles de style)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    domains: Mapped[list[BrandDomain]] = relationship(back_populates="brand", cascade="all, delete-orphan")


class BrandDomain(Base):
    """Domaine personnalisé d'une marque (ex. veille.cci.ci). Vérifié par un enregistrement DNS TXT."""

    __tablename__ = "brand_domains"
    id: Mapped[int] = mapped_column(primary_key=True)
    brand_id: Mapped[int] = mapped_column(ForeignKey("brands.id", ondelete="CASCADE"), index=True)
    domain: Mapped[str] = mapped_column(String(253), unique=True, index=True)
    token: Mapped[str] = mapped_column(String(64))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    brand: Mapped[Brand] = relationship(back_populates="domains")


class BrandAsset(Base):
    """Logo, favicon et image de partage d'une marque, ré-encodés côté serveur (aucun SVG accepté)."""

    __tablename__ = "brand_assets"
    __table_args__ = (UniqueConstraint("brand_id", "kind", name="uq_brand_assets_brand_kind"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    brand_id: Mapped[int] = mapped_column(ForeignKey("brands.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # logo | logo_dark | favicon | og
    mime: Mapped[str] = mapped_column(String(40))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    sha: Mapped[str] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)


class Company(Base):
    """Une PME abonnée (le « tenant »)."""

    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str] = mapped_column(String(2))  # code ISO pays du siège
    rccm: Mapped[str] = mapped_column(String(100), default="")
    # Profil de veille
    sectors: Mapped[list] = mapped_column(JSON, default=list)  # ex. ["informatique", "btp"]
    keywords: Mapped[list] = mapped_column(JSON, default=list)  # mots-clés libres
    excluded_keywords: Mapped[list] = mapped_column(JSON, default=list)
    target_countries: Mapped[list] = mapped_column(JSON, default=list)  # ex. ["CI","SN","CM"]
    min_amount: Mapped[float | None] = mapped_column(Float, nullable=True)  # dans la monnaie de l'entreprise
    max_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="XOF")
    language: Mapped[str] = mapped_column(String(2), default="fr")  # fr | en
    # Ouverture internationale
    scope: Mapped[str] = mapped_column(String(20), default="africa")  # africa | africa_world (marchés hors d'Afrique aussi)
    open_to_partnership: Mapped[bool] = mapped_column(Boolean, default=False)  # visible dans l'annuaire des partenaires
    partnership_offer: Mapped[str] = mapped_column(Text, default="")  # ce que l'entreprise apporte / recherche
    website: Mapped[str] = mapped_column(String(300), default="")
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)  # bloqué par l'administrateur
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("brands.id"), nullable=True, index=True)
    accepted_terms_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Capacité déclarée, comparée aux critères de qualification des dossiers (décision « on y va ou pas »)
    annual_turnover: Mapped[float | None] = mapped_column(Float, nullable=True)  # chiffre d'affaires annuel moyen
    years_in_business: Mapped[int | None] = mapped_column(Integer, nullable=True)
    similar_contracts: Mapped[int | None] = mapped_column(Integer, nullable=True)  # marchés similaires sur 5 ans
    staff_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    whatsapp_digits: Mapped[str] = mapped_column(String(20), default="", index=True)  # numéro normalisé (assistant)

    @validates("notify_whatsapp")
    def _sync_whatsapp(self, _key, value):
        self.whatsapp_digits = "".join(ch for ch in (value or "") if ch.isdigit())[:20]
        return value

    @property
    def is_foreign(self) -> bool:
        from .countries import is_african

        return not is_african(self.country)
    # Canaux d'envoi
    notify_email: Mapped[str] = mapped_column(String(200), default="")
    notify_whatsapp: Mapped[str] = mapped_column(String(30), default="")
    notify_telegram_chat: Mapped[str] = mapped_column(String(50), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    users: Mapped[list[User]] = relationship(back_populates="company")
    subscription: Mapped[Subscription | None] = relationship(back_populates="company", uselist=False)
    brand: Mapped[Brand | None] = relationship()


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    full_name: Mapped[str] = mapped_column(String(200), default="")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    # Sécurité
    token_version: Mapped[int] = mapped_column(Integer, default=0)  # +1 = déconnexion de toutes les sessions
    totp_secret_enc: Mapped[str] = mapped_column(String(300), default="")  # secret 2FA chiffré (Fernet)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    company: Mapped[Company] = relationship(back_populates="users")
    brand_admin_id: Mapped[int | None] = mapped_column(ForeignKey("brands.id"), nullable=True)  # administre cette marque


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), unique=True)
    plan: Mapped[str] = mapped_column(String(30), default="essentiel")
    status: Mapped[str] = mapped_column(String(20), default="trial")  # trial|active|past_due|cancelled
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    company: Mapped[Company] = relationship(back_populates="subscription")


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    transaction_id: Mapped[str] = mapped_column(String(80), unique=True)
    plan: Mapped[str] = mapped_column(String(30))
    amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    provider: Mapped[str] = mapped_column(String(20), default="cinetpay")
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("brands.id"), nullable=True, index=True)
    commission_pct: Mapped[float] = mapped_column(Float, default=0.0)  # part reversée à la plateforme (marque blanche)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    brand: Mapped[Brand | None] = relationship()


class Tender(Base):
    """Un avis d'appel d'offres collecté sur un portail."""

    __tablename__ = "tenders"
    __table_args__ = (UniqueConstraint("fingerprint"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    source_id: Mapped[str] = mapped_column(String(60), index=True)
    country: Mapped[str] = mapped_column(String(2), index=True)
    zone: Mapped[str] = mapped_column(String(20))  # UEMOA, CEMAC, EAC, SADC, CEDEAO, COMESA, UMA, INTERNATIONAL
    reference: Mapped[str] = mapped_column(String(200), default="")
    title: Mapped[str] = mapped_column(Text)
    buyer: Mapped[str] = mapped_column(String(300), default="")
    url: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="")
    amount_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    international: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # ouvert aux étrangers ? None = à vérifier
    local_partner: Mapped[bool] = mapped_column(Boolean, default=False)  # groupement / contenu local mentionné
    # Enrichissement par l'analyseur
    summary: Mapped[str] = mapped_column(Text, default="")  # français
    summary_en: Mapped[str] = mapped_column(Text, default="")
    checklist: Mapped[list] = mapped_column(JSON, default=list)  # français
    checklist_en: Mapped[list] = mapped_column(JSON, default=list)
    categories: Mapped[list] = mapped_column(JSON, default=list)
    requirements: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # critères extraits de l'avis (gonogo)
    analysis_engine: Mapped[str] = mapped_column(String(20), default="")

    def summary_for(self, lang: str) -> str:
        return (self.summary_en if lang == "en" else self.summary) or self.summary or self.summary_en

    def checklist_for(self, lang: str) -> list:
        return (self.checklist_en if lang == "en" else self.checklist) or self.checklist or self.checklist_en
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Match(Base):
    """Un appel d'offres jugé pertinent pour une entreprise."""

    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("company_id", "tender_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id"))
    score: Mapped[float] = mapped_column(Float)
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new|saved|applied|dismissed
    checklist_done: Mapped[list] = mapped_column(JSON, default=list)  # index des pièces déjà prêtes
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=now, nullable=True)
    tender: Mapped[Tender] = relationship()


class PartnerRequest(Base):
    """Demande de mise en relation entre deux entreprises (l'entreprise contactée a accepté d'être visible)."""

    __tablename__ = "partner_requests"
    __table_args__ = (UniqueConstraint("from_company_id", "to_company_id", "tender_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    from_company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    to_company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    tender_id: Mapped[int | None] = mapped_column(ForeignKey("tenders.id"), nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="sent")  # sent | accepted | declined
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    from_company: Mapped[Company] = relationship(foreign_keys=[from_company_id])
    to_company: Mapped[Company] = relationship(foreign_keys=[to_company_id])
    tender: Mapped[Tender | None] = relationship()


class RefreshToken(Base):
    """Jeton de rafraîchissement (application mobile). Seule l'empreinte SHA-256 est stockée.
    Rotation à chaque usage ; la réutilisation d'un jeton déjà consommé révoque toute la famille."""

    __tablename__ = "refresh_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    family: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    device: Mapped[str] = mapped_column(String(200), default="")


class RevokedSession(Base):
    """Session web fermée par « Se déconnecter » : refusée jusqu'à son expiration naturelle, même si le cookie
    a été copié entre-temps (les autres sessions de l'utilisateur restent ouvertes)."""

    __tablename__ = "revoked_sessions"
    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class DeviceToken(Base):
    """Jeton de notification push (Expo) d'un téléphone."""

    __tablename__ = "device_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token: Mapped[str] = mapped_column(String(200), unique=True)
    platform: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditLog(Base):
    """Journal d'audit : connexions, actions sensibles, actions d'administration, paiements."""

    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    company_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ip: Mapped[str] = mapped_column(String(64), default="")
    target: Mapped[str] = mapped_column(String(200), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Run(Base):
    """Journal des exécutions de la veille quotidienne."""

    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    errors: Mapped[list] = mapped_column(JSON, default=list)


class SourceHealth(Base):
    """État de chaque source, mis à jour à chaque veille : l'agent de supervision s'en sert pour
    basculer une source vers l'agent de navigation IA et prévenir l'exploitant."""

    __tablename__ = "source_health"
    source_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_count: Mapped[int] = mapped_column(Integer, default=0)
    total_runs: Mapped[int] = mapped_column(Integer, default=0)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    consecutive_empty: Mapped[int] = mapped_column(Integer, default=0)
    last_engine: Mapped[str] = mapped_column(String(20), default="")
    last_error: Mapped[str] = mapped_column(String(500), default="")
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)  # confiée à l'agent IA après échecs répétés
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def status(self) -> str:
        if not self.total_runs:
            return "jamais"
        if self.consecutive_failures:
            return "erreur"
        if self.consecutive_empty:
            return "vide"
        return "ok"


class CompanyDocument(Base):
    """Pièce administrative du coffre-fort de l'entreprise (fichier chiffré en base)."""

    __tablename__ = "company_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # code de vault.DOC_KINDS
    title: Mapped[str] = mapped_column(String(200), default="")
    filename: Mapped[str] = mapped_column(String(200), default="")
    mime: Mapped[str] = mapped_column(String(60), default="")
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    data_enc: Mapped[bytes] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TenderDossier(Base):
    """Dossier d'appel d'offres (DAO) déposé par une entreprise : texte extrait et critères lus dedans."""

    __tablename__ = "tender_dossiers"
    __table_args__ = (UniqueConstraint("company_id", "tender_id", name="uq_tender_dossiers_company_tender"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200), default="")
    pages: Mapped[int] = mapped_column(Integer, default=0)
    ocr: Mapped[bool] = mapped_column(Boolean, default=False)
    text: Mapped[str] = mapped_column(Text, default="")
    requirements: Mapped[dict] = mapped_column(JSON, default=dict)
    engine: Mapped[str] = mapped_column(String(20), default="rules")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WaMessage(Base):
    """Journal des échanges avec l'assistant WhatsApp (dédoublonnage des messages reçus, contexte)."""

    __tablename__ = "wa_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    wa_id: Mapped[str] = mapped_column(String(120), unique=True, index=True)  # identifiant du message chez Meta
    phone: Mapped[str] = mapped_column(String(20), index=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=True, index=True)
    direction: Mapped[str] = mapped_column(String(3), default="in")  # in | out
    kind: Mapped[str] = mapped_column(String(20), default="text")
    text: Mapped[str] = mapped_column(Text, default="")
    tender_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # appel d'offres en cours de discussion
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class PlannedProcurement(Base):
    """Ligne d'un plan de passation des marchés (PPM) : un marché que l'acheteur prévoit de lancer."""

    __tablename__ = "planned_procurements"
    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(120), default="")  # fichier ou source d'origine
    country: Mapped[str] = mapped_column(String(2), index=True)
    buyer: Mapped[str] = mapped_column(String(300), default="")
    title: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(60), default="")  # AOO, AON, DRP, consultation…
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="")
    amount_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    planned_launch: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    fiscal_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    categories: Mapped[list] = mapped_column(JSON, default=list)
    tender_id: Mapped[int | None] = mapped_column(ForeignKey("tenders.id", ondelete="SET NULL"), nullable=True)  # avis publié
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    tender: Mapped[Tender | None] = relationship()


class PlanMatch(Base):
    """Marché prévu rapproché d'une entreprise (alerte anticipée)."""

    __tablename__ = "plan_matches"
    __table_args__ = (UniqueConstraint("company_id", "plan_id", name="uq_plan_matches_company_plan"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("planned_procurements.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float, default=0)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new | watched | dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    plan: Mapped[PlannedProcurement] = relationship()


class Award(Base):
    """Résultat d'attribution : qui a gagné quel marché, chez quel acheteur, à quel prix."""

    __tablename__ = "awards"
    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(60), default="", index=True)
    country: Mapped[str] = mapped_column(String(2), index=True)
    buyer: Mapped[str] = mapped_column(String(300), default="", index=True)
    title: Mapped[str] = mapped_column(Text)
    reference: Mapped[str] = mapped_column(String(200), default="")
    supplier: Mapped[str] = mapped_column(String(300), default="", index=True)
    supplier_country: Mapped[str] = mapped_column(String(2), default="")
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="")
    amount_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    method: Mapped[str] = mapped_column(String(80), default="")
    awarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    categories: Mapped[list] = mapped_column(JSON, default=list)
    url: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BondProvider(Base):
    """Banque, assureur ou garant partenaire qui émet des cautions de soumission."""

    __tablename__ = "bond_providers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default="banque")  # banque | assurance | microfinance | garant
    countries: Mapped[list] = mapped_column(JSON, default=list)
    contact_email: Mapped[str] = mapped_column(String(200))
    contact_phone: Mapped[str] = mapped_column(String(40), default="")
    min_amount_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_amount_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    fee_pct: Mapped[float] = mapped_column(Float, default=1.0)  # commission annuelle indicative (% du montant)
    min_fee_usd: Mapped[float] = mapped_column(Float, default=0)
    processing_days: Mapped[int] = mapped_column(Integer, default=3)
    commission_pct: Mapped[float] = mapped_column(Float, default=0)  # part de la plateforme sur les frais
    brand_id: Mapped[int | None] = mapped_column(ForeignKey("brands.id", ondelete="CASCADE"), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BondRequest(Base):
    """Demande de cotation d'une caution de soumission, suivie jusqu'à l'émission."""

    __tablename__ = "bond_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("bond_providers.id", ondelete="CASCADE"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3))
    validity_days: Mapped[int] = mapped_column(Integer, default=120)
    status: Mapped[str] = mapped_column(String(20), default="envoyee")  # envoyee|cotee|acceptee|emise|refusee|annulee
    message: Mapped[str] = mapped_column(Text, default="")
    quote_fee: Mapped[float | None] = mapped_column(Float, nullable=True)
    quote_conditions: Mapped[str] = mapped_column(Text, default="")
    commission_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    token_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    provider: Mapped[BondProvider] = relationship()
    tender: Mapped[Tender] = relationship()
    company: Mapped[Company] = relationship()


class Consortium(Base):
    """Groupement d'entreprises formé pour répondre ensemble à un appel d'offres."""

    __tablename__ = "consortia"
    __table_args__ = (UniqueConstraint("tender_id", "lead_company_id", name="uq_consortia_tender_lead"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    lead_company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="preparation")  # preparation | depose | abandonne
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    tender: Mapped[Tender] = relationship()
    members: Mapped[list[ConsortiumMember]] = relationship(back_populates="consortium", cascade="all, delete-orphan")


class ConsortiumMember(Base):
    __tablename__ = "consortium_members"
    __table_args__ = (UniqueConstraint("consortium_id", "company_id", name="uq_consortium_members"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    consortium_id: Mapped[int] = mapped_column(ForeignKey("consortia.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="membre")  # chef_de_file | membre | sous_traitant
    share_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    consortium: Mapped[Consortium] = relationship(back_populates="members")
    company: Mapped[Company] = relationship()


class ConsortiumTask(Base):
    """Pièce ou tâche du dossier commun, confiée à un membre."""

    __tablename__ = "consortium_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    consortium_id: Mapped[int] = mapped_column(ForeignKey("consortia.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    assignee_company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="a_faire")  # a_faire | en_cours | fait
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    assignee: Mapped[Company | None] = relationship()


class ConsortiumMessage(Base):
    __tablename__ = "consortium_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    consortium_id: Mapped[int] = mapped_column(ForeignKey("consortia.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    company: Mapped[Company] = relationship()


class Draft(Base):
    """Pièce de l'offre rédigée avec l'assistant (champs saisis et texte modifié par l'entreprise)."""

    __tablename__ = "drafts"
    __table_args__ = (UniqueConstraint("company_id", "tender_id", "kind", name="uq_drafts_company_tender_kind"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    body: Mapped[str] = mapped_column(Text, default="")
    engine: Mapped[str] = mapped_column(String(20), default="modele")  # modele | ia
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
