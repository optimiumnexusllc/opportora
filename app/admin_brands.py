"""Console « Marques » : la marque blanche de bout en bout.

Un administrateur de la plateforme gère toutes les marques. Un administrateur de marque
(`User.brand_admin_id`) n'accède qu'à la sienne, et jamais aux réglages réservés à la plateforme
(commission, mention « propulsé par », statut). Chaque modification est validée, versionnée et tracée.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Literal, get_args, get_origin

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import auth, branding
from .branding import Brand, BrandAsset, BrandConfig, BrandDomain, Txt
from .config import get_settings
from .countries import COUNTRIES
from .db import get_db
from .engines.analyzers import CATEGORIES
from .fx import to_usd
from .models import Company, Payment, Subscription, User
from .security import audit, csrf_protect, decrypt, encrypt

router = APIRouter(prefix="/admin/marques", include_in_schema=False)
CSRF = [Depends(csrf_protect)]

TABS = {  # onglet : (titre, section de configuration éditée de façon générique)
    "identite": ("Identité", None),
    "theme": ("Thème", "theme"),
    "contenus": ("Textes", "content"),
    "domaines": ("Domaines", None),
    "fonctions": ("Fonctions", "features"),
    "couverture": ("Couverture", None),
    "tarifs": ("Tarifs", None),
    "emails": ("E-mails", "email"),
    "legal": ("Mentions légales", "legal"),
    "paiements": ("Paiements", None),
    "mobile": ("Application mobile", "mobile"),
    "seo": ("Référencement", "seo"),
    "equipe": ("Administrateurs", None),
    "avance": ("Import et export", None),
}
CHOICE_LABELS = {
    "same": "Identique au texte", "comfortable": "Confortable", "compact": "Compacte",
    "light": "Claire", "ink": "Couleur encre", "primary": "Couleur d'action",
    "network": "Tout le réseau", "brand": "Entreprises de la marque", "fr": "Français", "en": "English",
}
PLATFORM_ONLY = {"features.powered_by", "payments.commission_pct"}

LABELS = {
    "theme.ink": ("Encre", "Texte principal et en-tête sombre."),
    "theme.paper": ("Fond de page", ""),
    "theme.surface": ("Fond des documents", "Cartes, formulaires et avis d'appel d'offres."),
    "theme.primary": ("Couleur d'action", "Boutons et liens. Le texte des boutons s'adapte automatiquement."),
    "theme.accent": ("Couleur de distinction", "Partie colorée du logo texte, cachets, mises en avant."),
    "theme.danger": ("Couleur d'alerte", "Dates limites proches et erreurs."),
    "theme.font": ("Police du texte", ""),
    "theme.heading_font": ("Police des titres", ""),
    "theme.radius": ("Arrondi des angles (px)", "0 pour des angles droits, 20 au maximum."),
    "theme.density": ("Densité", "La densité compacte resserre les tableaux et formulaires."),
    "theme.header_style": ("En-tête", "Clair, couleur encre ou couleur d'action."),
    "theme.logo_accent": ("Partie colorée du nom", "Lettres du nom écrites en couleur de distinction quand il n'y a pas de logo image."),
    "theme.logo_height": ("Hauteur du logo (px)", ""),
    "content.tagline": ("Signature", "Courte phrase sous le nom."),
    "content.hero_title": ("Titre de la page d'accueil", ""),
    "content.hero_text": ("Texte de la page d'accueil", ""),
    "content.footer_text": ("Texte du pied de page", ""),
    "content.support_email": ("E-mail du support", ""),
    "content.support_phone": ("Téléphone du support", ""),
    "content.support_whatsapp": ("WhatsApp du support", "Numéro au format international, par exemple +225…"),
    "content.website": ("Site institutionnel", "Adresse en https://"),
    "content.social_linkedin": ("LinkedIn", "Adresse en https://"),
    "content.social_x": ("X", "Adresse en https://"),
    "content.social_facebook": ("Facebook", "Adresse en https://"),
    "legal.legal_name": ("Raison sociale", ""),
    "legal.legal_form": ("Forme juridique", ""),
    "legal.registration": ("Immatriculation", ""),
    "legal.address": ("Siège", ""),
    "legal.director": ("Directeur de la publication", ""),
    "legal.hosting": ("Hébergeur", ""),
    "legal.governing_law": ("Droit applicable", "Complète la phrase « Les présentes sont régies par … »."),
    "legal.extra_terms": ("Clauses complémentaires", "Ajoutées à la fin des conditions générales."),
    "features.signup_open": ("Inscriptions ouvertes", "Décoché : seuls les comptes existants peuvent se connecter."),
    "features.show_pricing": ("Afficher les tarifs publics", ""),
    "features.partners": ("Mise en relation entre entreprises", ""),
    "features.partner_scope": ("Annuaire des partenaires", "Qui vos clients peuvent trouver pour former un groupement."),
    "features.international": ("Entreprises étrangères et marchés hors d'Afrique", ""),
    "features.whatsapp": ("Alertes WhatsApp", ""),
    "features.telegram": ("Alertes Telegram", ""),
    "features.mobile_app": ("Notifications de l'application mobile", ""),
    "features.powered_by": ("Mention « propulsé par Opportora »", "Réglage réservé à la plateforme."),
    "features.languages": ("Langues proposées", ""),
    "features.default_language": ("Langue par défaut", ""),
    "email.from_name": ("Nom de l'expéditeur", "Vide : nom de la marque."),
    "email.from_address": ("Adresse d'envoi", "Le domaine doit être autorisé (SPF, DKIM) chez le prestataire d'envoi."),
    "email.reply_to": ("Adresse de réponse", ""),
    "email.footer": ("Pied des e-mails", ""),
    "mobile.app_name": ("Nom de l'application", ""),
    "mobile.ios_url": ("Lien App Store", "Adresse en https://"),
    "mobile.android_url": ("Lien Google Play", "Adresse en https://"),
    "seo.title": ("Titre des pages", "Vide : nom et signature."),
    "seo.description": ("Description", "Affichée par les moteurs de recherche."),
    "seo.noindex": ("Masquer aux moteurs de recherche", "Utile pendant la préparation d'une marque."),
}


# ------------------------------------------------------------------------------ accès ---
def _user(request: Request, db: Session) -> User:
    try:
        user = auth.current_user(request, db, None)
    except HTTPException:
        raise HTTPException(303, headers={"Location": "/connexion"}) from None
    if not (user.is_admin or user.brand_admin_id):
        raise HTTPException(404)
    s = get_settings()
    if s.admin_require_2fa and s.environment == "production" and not user.totp_enabled:
        raise HTTPException(303, headers={"Location": "/app/securite?error=admin2fa"})
    return user


def platform_admin(request: Request, db: Session = Depends(get_db)) -> User:
    user = _user(request, db)
    if not user.is_admin:
        raise HTTPException(303, headers={"Location": "/admin/marques"})
    return user


def brand_access(slug: str, request: Request, db: Session = Depends(get_db)) -> tuple[User, Brand]:
    user = _user(request, db)
    brand = db.scalar(select(Brand).where(Brand.slug == slug))
    if brand is None or not (user.is_admin or user.brand_admin_id == brand.id):
        raise HTTPException(404)
    return user, brand


def _page(request: Request, name: str, user: User, **ctx):
    from .main import page

    return page(request, name, user, section="brands", **ctx)


# ------------------------------------------------------------------ champs génériques ---
def _kind(annotation, default) -> tuple[str, tuple]:
    if annotation is Txt:
        return "txt", ()
    if annotation is bool:
        return "bool", ()
    if annotation is int:
        return "int", ()
    if annotation is float:
        return "float", ()
    if get_origin(annotation) is Literal:
        return "choice", get_args(annotation)
    if get_origin(annotation) is list:
        inner = get_args(annotation)[0]
        return ("multi", get_args(inner)) if get_origin(inner) is Literal else ("list", ())
    if isinstance(default, str) and default.startswith("#") and len(default) == 7:
        return "color", ()
    return "text", ()


def fields_for(section: str, cfg: BrandConfig, user: User) -> list[dict]:
    model = getattr(cfg, section)
    out = []
    for name, info in type(model).model_fields.items():
        key = f"{section}.{name}"
        if key in PLATFORM_ONLY and not user.is_admin:
            continue
        kind, choices = _kind(info.annotation, info.default)
        label, help_ = LABELS.get(key, (name, ""))
        long_text = name in ("hero_text", "footer_text", "extra_terms", "footer", "description")
        out.append({"name": name, "kind": kind, "choices": choices, "label": label, "help": help_,
                    "value": getattr(model, name), "long": long_text,
                    "min": next((m.ge for m in info.metadata if hasattr(m, "ge")), None),
                    "max": next((m.le for m in info.metadata if hasattr(m, "le")), None)})
    return out


def parse_section(section: str, cfg: BrandConfig, form, user: User) -> dict:
    """Formulaire → dictionnaire de la section. Les champs absents gardent leur valeur (cases à cocher exceptées)."""
    current = getattr(cfg, section).model_dump()
    for f in fields_for(section, cfg, user):
        n = f["name"]
        if f["kind"] == "txt":
            current[n] = {"fr": form.get(f"{n}__fr", "").strip()[:2000], "en": form.get(f"{n}__en", "").strip()[:2000]}
        elif f["kind"] == "bool":
            current[n] = form.get(n) == "on"
        elif f["kind"] == "multi":
            current[n] = [v for v in form.getlist(n) if v in f["choices"]]
        elif f["kind"] == "list":
            current[n] = [v.strip() for v in form.get(n, "").replace(";", ",").split(",") if v.strip()][:200]
        elif n in form:
            raw = form.get(n, "").strip()
            if f["kind"] in ("int", "float"):
                try:
                    current[n] = int(raw) if f["kind"] == "int" else float(raw.replace(",", "."))
                except ValueError:
                    current[n] = raw  # la validation pydantic produira un message clair
            else:
                current[n] = raw[:500]
    return current


def _errors(exc: ValidationError) -> list[str]:
    return [f"{' › '.join(str(p) for p in e['loc'])} : {e['msg']}" for e in exc.errors()]


def sender_allowed(brand: Brand, address: str) -> bool:
    """Adresse d'expéditeur des e-mails de la marque : vide (adresse de la plateforme) ou sur un domaine
    vérifié de la marque. Sinon un partenaire pourrait envoyer, par le serveur SMTP de la plateforme,
    des e-mails au nom de n'importe qui."""
    if not address:
        return True
    domain = address.rsplit("@", 1)[-1].lower().strip()
    return "@" in address and any(d.verified_at and (domain == d.domain or domain.endswith("." + d.domain))
                                  for d in brand.domains)


def _save(db: Session, request: Request, user: User, brand: Brand, data: dict, what: str) -> BrandConfig:
    cfg = BrandConfig.model_validate(data)
    if not user.is_admin and cfg.email.from_address != branding.load_config(brand).email.from_address \
            and not sender_allowed(brand, cfg.email.from_address):
        raise ValidationError.from_exception_data("BrandConfig", [{
            "type": "value_error", "loc": ("email", "from_address"),
            "ctx": {"error": "l'adresse d'expéditeur doit appartenir à un domaine vérifié de la marque"},
            "input": cfg.email.from_address}])
    brand.config = cfg.model_dump(mode="json")
    branding.bump(brand)
    db.commit()
    audit(db, "brand_update", request, user, brand.slug, section=what, version=brand.version)
    return cfg


def _render(request: Request, user: User, brand: Brand, db: Session, tab: str, errors: list[str] | None = None,
            saved: bool = False, cfg: BrandConfig | None = None, **extra):
    bv = branding.view(brand, db)
    cfg = cfg or bv.cfg
    section = TABS[tab][1]
    stats = brand_stats(db, brand)
    admins = db.scalars(select(User).where(User.brand_admin_id == brand.id)).all()
    pay = cfg.payments
    return _page(request, "admin_brand.html", user, b=brand, bv=bv, cfg=cfg, tab=tab, tabs=TABS, errors=errors or [],
                 saved=saved, fields=fields_for(section, cfg, user) if section else [], section_key=section,
                 warnings=branding.theme_warnings(cfg.theme), stats=stats, admins=admins,
                 domains=brand.domains, txt_name=branding.txt_record_name, txt_value=branding.txt_record_value,
                 asset_rules=branding.ASSET_RULES, plans=_plan_rows(cfg),
                 has_stripe_key=bool(pay.stripe_secret_enc), has_stripe_webhook=bool(pay.stripe_webhook_secret_enc),
                 countries=COUNTRIES, sectors=CATEGORIES, choice_labels=CHOICE_LABELS, platform_host=get_settings().base_url.split("//", 1)[-1],
                 **extra)


def _plan_rows(cfg: BrandConfig) -> list[dict]:
    from .billing import PLANS

    rows = []
    for code, p in PLANS.items():
        o = cfg.pricing.plans.get(code)
        rows.append({"code": code, "default": p, "o": o or branding.PlanOverride()})
    return rows


def brand_stats(db: Session, brand: Brand) -> dict:
    now = datetime.now(UTC)
    companies = db.scalar(select(func.count(Company.id)).where(Company.brand_id == brand.id)) or 0
    active = db.scalar(select(func.count(Subscription.id)).join(Company).where(
        Company.brand_id == brand.id, Subscription.status == "active", Subscription.current_period_end > now)) or 0
    trials = db.scalar(select(func.count(Subscription.id)).join(Company).where(
        Company.brand_id == brand.id, Subscription.status == "trial", Subscription.current_period_end > now)) or 0
    paid = db.execute(select(Payment.amount, Payment.currency, Payment.commission_pct).where(
        Payment.brand_id == brand.id, Payment.status == "paid", Payment.created_at >= now - timedelta(days=30))).all()
    revenue = sum(to_usd(a, c) or 0 for a, c, _ in paid)
    commission = sum((to_usd(a, c) or 0) * (pct or 0) / 100 for a, c, pct in paid)
    return {"companies": companies, "active": active, "trials": trials, "revenue_30d_usd": round(revenue),
            "commission_30d_usd": round(commission)}


# ------------------------------------------------------------------------------ pages ---
@router.get("", response_class=HTMLResponse)
def brands(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    if not user.is_admin:  # un administrateur de marque arrive directement sur la sienne
        brand = db.get(Brand, user.brand_admin_id)
        return RedirectResponse(f"/admin/marques/{brand.slug}", status_code=303)
    branding.ensure_default_brand(db)
    rows = [(b, brand_stats(db, b), branding.view(b, db)) for b in
            db.scalars(select(Brand).order_by(Brand.is_default.desc(), Brand.name))]
    return _page(request, "admin_brands.html", user, rows=rows, error=request.query_params.get("error", ""))


@router.post("", dependencies=CSRF)
def create_brand(request: Request, name: str = Form(...), slug: str = Form(...), copy_from: str = Form(""),
                 user: User = Depends(platform_admin), db: Session = Depends(get_db)):
    slug = slug.strip().lower()
    if not branding.SLUG.match(slug) or db.scalar(select(Brand).where(Brand.slug == slug)):
        return RedirectResponse("/admin/marques?error=slug", status_code=303)
    base = db.scalar(select(Brand).where(Brand.slug == copy_from)) if copy_from else None
    cfg = branding.load_config(base) if base else BrandConfig()
    data = cfg.model_dump(mode="json")
    data["payments"] = BrandConfig().payments.model_dump()  # les clés de paiement ne sont jamais copiées
    if not base:
        data["content"]["tagline"] = {"fr": "", "en": ""}
    brand = Brand(slug=slug, name=name.strip()[:80] or slug, config=data)
    db.add(brand)
    db.commit()
    audit(db, "brand_create", request, user, slug, copy_from=copy_from)
    return RedirectResponse(f"/admin/marques/{slug}", status_code=303)


@router.get("/{slug}", response_class=HTMLResponse)
def brand_page(request: Request, tab: str = "identite", access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    tab = tab if tab in TABS else "identite"
    return _render(request, user, brand, db, tab, saved=request.query_params.get("ok") == "1",
                   errors=[request.query_params["err"]] if request.query_params.get("err") in MESSAGES else [],
                   message=MESSAGES.get(request.query_params.get("err", ""), ""))


MESSAGES = {
    "image": "Image refusée : PNG, JPEG ou WebP de 2 Mo au plus.",
    "domain": "Nom de domaine invalide ou déjà utilisé.",
    "admin": "Aucun utilisateur avec cet e-mail.",
    "json": "Fichier de configuration invalide.",
    "default": "La marque par défaut ne peut pas être suspendue.",
}


def _back(slug: str, tab: str, ok: bool = True, err: str = "") -> RedirectResponse:
    q = f"tab={tab}" + ("&ok=1" if ok and not err else "") + (f"&err={err}" if err else "")
    return RedirectResponse(f"/admin/marques/{slug}?{q}", status_code=303)


@router.post("/{slug}/section/{tab}", dependencies=CSRF)
async def save_section(tab: str, request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    if tab not in TABS or TABS[tab][1] is None:
        raise HTTPException(404)
    section = TABS[tab][1]
    form = await request.form()
    cfg = branding.load_config(brand)
    data = cfg.model_dump(mode="json")
    data[section] = parse_section(section, cfg, form, user)
    try:
        _save(db, request, user, brand, data, section)
    except ValidationError as exc:
        return _render(request, user, brand, db, tab, errors=_errors(exc))
    return _back(brand.slug, tab)


@router.post("/{slug}/identite", dependencies=CSRF)
def save_identity(request: Request, name: str = Form(...), status: str = Form(""), access=Depends(brand_access),
                  db: Session = Depends(get_db)):
    user, brand = access
    brand.name = name.strip()[:80] or brand.name
    if user.is_admin and status in ("active", "suspended"):
        if brand.is_default and status == "suspended":
            return _back(brand.slug, "identite", err="default")
        brand.status = status
    branding.bump(brand)
    db.commit()
    audit(db, "brand_update", request, user, brand.slug, section="identity", status=brand.status)
    return _back(brand.slug, "identite")


@router.post("/{slug}/images/{kind}", dependencies=CSRF)
async def upload_asset(kind: str, request: Request, file: UploadFile = File(...), access=Depends(brand_access),
                       db: Session = Depends(get_db)):
    user, brand = access
    if kind not in branding.ASSET_RULES:
        raise HTTPException(404)
    raw = await file.read(branding.MAX_UPLOAD + 1)
    try:
        branding.save_asset(db, brand, kind, raw)
    except ValueError:
        return _back(brand.slug, "identite", err="image")
    branding.bump(brand)
    db.commit()
    audit(db, "brand_asset", request, user, brand.slug, kind=kind)
    return _back(brand.slug, "identite")


@router.post("/{slug}/images/{kind}/supprimer", dependencies=CSRF)
def delete_asset(kind: str, request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    a = db.scalar(select(BrandAsset).where(BrandAsset.brand_id == brand.id, BrandAsset.kind == kind))
    if a:
        db.delete(a)
        branding.bump(brand)
        db.commit()
        audit(db, "brand_asset_delete", request, user, brand.slug, kind=kind)
    return _back(brand.slug, "identite")


@router.post("/{slug}/domaines", dependencies=CSRF)
def add_domain(request: Request, domain: str = Form(...), access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    if db.scalar(select(BrandDomain).where(BrandDomain.domain == branding.normalize_host(domain))):
        return _back(brand.slug, "domaines", err="domain")
    try:
        d = branding.new_domain(brand, domain)
    except ValueError:
        return _back(brand.slug, "domaines", err="domain")
    db.add(d)
    db.commit()
    audit(db, "brand_domain_add", request, user, d.domain, brand=brand.slug)
    return _back(brand.slug, "domaines")


def _domain(db: Session, brand: Brand, domain_id: int) -> BrandDomain:
    d = db.get(BrandDomain, domain_id)
    if d is None or d.brand_id != brand.id:
        raise HTTPException(404)
    return d


@router.post("/{slug}/domaines/{domain_id}/verifier", dependencies=CSRF)
def verify_domain(domain_id: int, request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    d = _domain(db, brand, domain_id)
    ok = branding.check_domain(d)
    if ok:
        branding.bump(brand)
    db.commit()
    audit(db, "brand_domain_check", request, user, d.domain, ok=ok)
    return _back(brand.slug, "domaines", ok=ok)


@router.post("/{slug}/domaines/{domain_id}/supprimer", dependencies=CSRF)
def remove_domain(domain_id: int, request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    d = _domain(db, brand, domain_id)
    db.delete(d)
    branding.bump(brand)
    db.commit()
    audit(db, "brand_domain_remove", request, user, d.domain)
    return _back(brand.slug, "domaines")


@router.post("/{slug}/couverture", dependencies=CSRF)
async def save_coverage(request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    form = await request.form()
    cfg = branding.load_config(brand)
    data = cfg.model_dump(mode="json")
    data["coverage"] = {
        "allowed_countries": [c for c in form.getlist("allowed_countries") if c in COUNTRIES],
        "default_countries": [c for c in form.getlist("default_countries") if c in COUNTRIES],
        "default_sectors": [s for s in form.getlist("default_sectors") if s in CATEGORIES],
    }
    allowed = data["coverage"]["allowed_countries"]
    if allowed:  # un pays par défaut doit être autorisé
        data["coverage"]["default_countries"] = [c for c in data["coverage"]["default_countries"] if c in allowed]
    _save(db, request, user, brand, data, "coverage")
    return _back(brand.slug, "couverture")


@router.post("/{slug}/tarifs", dependencies=CSRF)
async def save_pricing(request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    from .billing import PLANS

    user, brand = access
    form = await request.form()
    cfg = branding.load_config(brand)
    data = cfg.model_dump(mode="json")

    def num(key: str):
        raw = form.get(key, "").replace(" ", "").strip()
        return int(raw) if raw.isdigit() else None

    plans = {}
    for code in PLANS:
        plans[code] = {"enabled": form.get(f"{code}__enabled") == "on",
                       "name": {"fr": form.get(f"{code}__name_fr", "").strip()[:40],
                                "en": form.get(f"{code}__name_en", "").strip()[:40]},
                       "price_fcfa": num(f"{code}__fcfa"), "price_usd": num(f"{code}__usd"),
                       "price_eur": num(f"{code}__eur")}
    if not any(p["enabled"] for p in plans.values()):
        plans[next(iter(PLANS))]["enabled"] = True  # au moins une formule
    trial_plan = form.get("trial_plan", "pro")
    data["pricing"] = {"plans": plans, "trial_days": num("trial_days") if num("trial_days") is not None else 14,
                       "trial_plan": trial_plan}
    try:
        _save(db, request, user, brand, data, "pricing")
    except ValidationError as exc:
        return _render(request, user, brand, db, "tarifs", errors=_errors(exc))
    return _back(brand.slug, "tarifs")


@router.post("/{slug}/paiements", dependencies=CSRF)
def save_payments(request: Request, mode: str = Form("platform"), stripe_secret: str = Form(""),
                  stripe_webhook_secret: str = Form(""), commission_pct: str = Form(""), clear_keys: str = Form(""),
                  access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    cfg = branding.load_config(brand)
    pay = cfg.payments.model_dump()
    pay["mode"] = mode if mode in ("platform", "own_stripe") else "platform"
    errors = []
    if stripe_secret.strip():
        if not stripe_secret.strip().startswith(("sk_live_", "sk_test_", "rk_live_", "rk_test_")):
            errors.append("La clé secrète Stripe commence par sk_live_, sk_test_, rk_live_ ou rk_test_.")
        else:
            pay["stripe_secret_enc"] = encrypt(stripe_secret.strip())
    if stripe_webhook_secret.strip():
        if not stripe_webhook_secret.strip().startswith("whsec_"):
            errors.append("Le secret de signature du webhook commence par whsec_.")
        else:
            pay["stripe_webhook_secret_enc"] = encrypt(stripe_webhook_secret.strip())
    if clear_keys == "on":
        pay["stripe_secret_enc"], pay["stripe_webhook_secret_enc"], pay["mode"] = "", "", "platform"
    if pay["mode"] == "own_stripe" and not (pay["stripe_secret_enc"] and pay["stripe_webhook_secret_enc"]):
        errors.append("Le mode « compte Stripe de la marque » demande la clé secrète et le secret du webhook.")
    if user.is_admin and commission_pct.strip():
        try:
            pay["commission_pct"] = float(commission_pct.replace(",", "."))
        except ValueError:
            errors.append("Commission : nombre attendu.")
    if errors:
        return _render(request, user, brand, db, "paiements", errors=errors)
    data = cfg.model_dump(mode="json")
    data["payments"] = pay
    try:
        _save(db, request, user, brand, data, "payments")
    except ValidationError as exc:
        return _render(request, user, brand, db, "paiements", errors=_errors(exc))
    return _back(brand.slug, "paiements")


@router.post("/{slug}/equipe", dependencies=CSRF)
def add_brand_admin(request: Request, email: str = Form(...), access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    target = db.scalar(select(User).where(User.email == email.strip().lower()))
    if target is None or target.is_admin:
        return _back(brand.slug, "equipe", err="admin")
    # Un administrateur de marque ne peut nommer qu'un utilisateur d'une entreprise cliente de sa marque, et ne
    # peut pas retirer à une autre marque son administrateur. L'opérateur de la plateforme n'a pas ces limites.
    if not user.is_admin and (target.company is None or target.company.brand_id != brand.id
                              or target.brand_admin_id not in (None, brand.id)):
        return _back(brand.slug, "equipe", err="admin")
    target.brand_admin_id = brand.id
    db.commit()
    audit(db, "brand_admin_add", request, user, target.email, brand=brand.slug)
    return _back(brand.slug, "equipe")


@router.post("/{slug}/equipe/{user_id}/retirer", dependencies=CSRF)
def remove_brand_admin(user_id: int, request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    target = db.get(User, user_id)
    if target and target.brand_admin_id == brand.id and target.id != user.id:
        target.brand_admin_id = None
        db.commit()
        audit(db, "brand_admin_remove", request, user, target.email, brand=brand.slug)
    return _back(brand.slug, "equipe")


EXPORT_EXCLUDE = {"payments": {"stripe_secret_enc", "stripe_webhook_secret_enc"}}


@router.get("/{slug}/export.json")
def export_config(request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    user, brand = access
    cfg = branding.load_config(brand)
    data = {"opportora_brand": 1, "name": brand.name, "config": cfg.model_dump(mode="json", exclude=EXPORT_EXCLUDE)}
    audit(db, "brand_export", request, user, brand.slug)
    return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="marque-{brand.slug}.json"'})


class _Import(BaseModel):
    opportora_brand: int
    name: str = ""
    config: dict


@router.post("/{slug}/import", dependencies=CSRF)
async def import_config(request: Request, file: UploadFile = File(...), access=Depends(brand_access),
                        db: Session = Depends(get_db)):
    user, brand = access
    raw = await file.read(256 * 1024 + 1)
    try:
        payload = _Import.model_validate_json(raw[:256 * 1024])
        current = branding.load_config(brand)
        incoming = dict(payload.config)
        incoming["payments"] = current.payments.model_dump()  # jamais de clés de paiement par import
        if not user.is_admin:
            incoming.setdefault("features", {})["powered_by"] = current.features.powered_by
        _save(db, request, user, brand, incoming, "import")
    except (ValidationError, ValueError):
        return _back(brand.slug, "avance", err="json")
    return _back(brand.slug, "avance")


@router.post("/{slug}/reinitialiser/{tab}", dependencies=CSRF)
def reset_section(tab: str, request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    """Remet une section à ses valeurs d'origine (les réglages réservés à la plateforme sont conservés)."""
    user, brand = access
    if tab not in TABS or TABS[tab][1] is None:
        raise HTTPException(404)
    section = TABS[tab][1]
    cfg = branding.load_config(brand)
    data = cfg.model_dump(mode="json")
    fresh = getattr(BrandConfig(), section).model_dump(mode="json")
    if section == "features" and not user.is_admin:
        fresh["powered_by"] = cfg.features.powered_by
    data[section] = fresh
    _save(db, request, user, brand, data, f"reset:{section}")
    return _back(brand.slug, tab)


@router.get("/{slug}/entreprises", response_class=HTMLResponse)
def brand_companies(request: Request, access=Depends(brand_access), db: Session = Depends(get_db)):
    """Les entreprises clientes de la marque (lecture seule pour un administrateur de marque)."""
    user, brand = access
    companies = db.scalars(select(Company).where(Company.brand_id == brand.id).order_by(Company.id.desc()).limit(500)).all()
    return _render(request, user, brand, db, "identite", companies=companies, show_companies=True)


def brand_stripe_secret(cfg: BrandConfig) -> str:
    return decrypt(cfg.payments.stripe_secret_enc) if cfg.payments.stripe_secret_enc else ""
