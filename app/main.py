"""Application web + API de Opportora (FastAPI)."""
from __future__ import annotations

import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import auth, billing, branding
from .auth import admin_user, create_token, current_user, session_cookie_name
from .config import BASE_DIR, get_settings
from .countries import COUNTRIES, REGIONS, country_name, currency_of, is_african, is_known, world
from .db import SessionLocal, get_db, init_db
from .engines.analyzers import CATEGORIES
from .engines.base import load_sources
from .engines.openness import foreign_extras
from .i18n import LANGS, SECTORS, reason_text, sector_label, translator
from .models import Company, Match, PartnerRequest, Payment, Run, Tender, User
from .notify import send_partner_request
from .security import (
    SecurityHeadersMiddleware,
    audit,
    csrf_protect,
    csrf_token,
    decrypt,
    encrypt,
    hash_password,
    limiter,
    needs_rehash,
    new_totp_secret,
    password_problem,
    qr_svg,
    rate_limit,
    totp_uri,
    verify_password,
    verify_totp,
)

log = logging.getLogger("opportora")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    if settings.environment == "production":
        weak = ("change-me", "remplacez", "changez", "example", "secret")
        if any(w in settings.secret_key.lower() for w in weak) or len(set(settings.secret_key)) < 12 \
                or len(settings.secret_key) < 32:
            raise RuntimeError("OPP_SECRET_KEY doit être une chaîne aléatoire d'au moins 32 caractères")
    else:
        init_db()  # en production, le schéma est géré par les migrations Alembic
    try:
        with SessionLocal() as db:
            branding.ensure_default_brand(db)  # la marque Opportora existe toujours
    except Exception:  # noqa: BLE001 - base pas encore migrée : la marque sera créée à la première requête
        log.warning("marque par défaut non créée au démarrage (migrations en attente ?)")
    if settings.sentry_dsn:
        try:
            import sentry_sdk

            sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.environment, traces_sample_rate=0.05)
        except ImportError:
            log.warning("sentry-sdk absent : suivi des erreurs désactivé")
    yield


app = FastAPI(title=f"{settings.app_name} API", version="3.0.0", lifespan=lifespan,
              docs_url=None if settings.environment == "production" else "/docs",
              redoc_url=None, openapi_url=None if settings.environment == "production" else "/openapi.json")
app.add_middleware(SecurityHeadersMiddleware)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
CSRF = [Depends(csrf_protect)]


templates = Jinja2Templates(directory=BASE_DIR / "templates")
def _asset_version() -> str:
    """Empreinte des fichiers statiques : le cache des navigateurs se renouvelle à chaque déploiement."""
    import hashlib

    h = hashlib.sha256()
    for name in ("app.css", "app.js"):
        f = BASE_DIR / "static" / name
        if f.exists():
            h.update(f.read_bytes())
    return h.hexdigest()[:10]


templates.env.globals.update(settings=settings, COUNTRIES=COUNTRIES, REGIONS=REGIONS, PLANS=billing.PLANS,
                             plans_for=billing.plans_for, plan_name=billing.plan_name, resolved_plans=billing.resolved_plans,
                             SECTOR_CODES=list(SECTORS), sector_label=sector_label, price_for=billing.price_for,
                             country_name=country_name, WORLD=world, FONTS=branding.FONTS, readable_on=branding.readable_on,
                             reason_text=reason_text, days_left=lambda d: _days_left(d),
                             YEAR=datetime.now(UTC).year, ASSET_VERSION=_asset_version())
def _days_left(deadline: datetime | None) -> int | None:
    """Jours pleins restants avant une date limite (négatif si dépassée)."""
    if deadline is None:
        return None
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=UTC)
    return (deadline.date() - datetime.now(UTC).date()).days


FRENCH_SPEAKING = {"FR", "BE", "CH", "LU", "MC", "CA", "HT", "LB"}
PREVIEW_COOKIE = "opp_preview"


def brand_parts(name: str | None = None, accent: str | None = None) -> tuple[str, str, str]:
    """« Opportora » → (« Opp », « or », « tora ») : la partie dorée du logo texte."""
    name = name or settings.app_name
    accent = settings.brand_accent if accent is None else accent
    i = name.lower().find(accent.lower()) if accent else -1
    if i < 0:
        return name, "", ""
    return name[:i], name[i:i + len(accent)], name[i + len(accent):]


def current_brand(request: Request, user: User | None = None) -> branding.BrandView:
    """Marque servie pour cette requête : celle du domaine appelé, ou la marque prévisualisée
    par un administrateur autorisé (paramètre ?apercu=<marque>)."""
    cached = getattr(request.state, "brand", None)
    if cached is not None and user is None:
        return cached
    with SessionLocal() as db:
        brand = branding.resolve(db, request.headers.get("host", ""))
        slug = request.query_params.get("apercu") or request.cookies.get(PREVIEW_COOKIE)
        if slug and user and (user.is_admin or user.brand_admin_id):
            other = db.scalar(select(branding.Brand).where(branding.Brand.slug == slug))
            if other and (user.is_admin or user.brand_admin_id == other.id):
                brand = other
                request.state.preview = slug
        bv = branding.view(brand, db)
    request.state.brand = bv
    return bv


def detect_lang(request: Request, user: User | None = None, bv: branding.BrandView | None = None) -> str:
    if user and user.company and user.company.language in LANGS:
        lang = user.company.language
    else:
        chosen = request.query_params.get("lang") or request.cookies.get("lang")
        if chosen in LANGS:
            lang = chosen
        elif bv is not None:
            lang = bv.cfg.features.default_language
        else:
            lang = "en" if request.headers.get("accept-language", "fr")[:2].lower() == "en" else "fr"
    return bv.lang_ok(lang) if bv else lang


def page(request: Request, name: str, user: User | None = None, status_code: int = 200, **ctx) -> HTMLResponse:
    bv = current_brand(request, user)
    lang = detect_lang(request, user, bv)
    response = templates.TemplateResponse(
        request, name, {"user": user, "lang": lang, "t": translator(lang), "csrf": csrf_token(request),
                        "brand": bv, "B": lambda section, field: bv.text(section, field, lang),
                        "preview": getattr(request.state, "preview", None), **ctx},
        status_code=status_code)
    if request.query_params.get("lang") in LANGS:
        response.set_cookie("lang", request.query_params["lang"], max_age=365 * 86400, samesite="lax")
    if request.query_params.get("apercu") and getattr(request.state, "preview", None):
        response.set_cookie(PREVIEW_COOKIE, request.state.preview, max_age=3600, httponly=True, samesite="lax")
    elif request.query_params.get("apercu") == "":
        response.delete_cookie(PREVIEW_COOKIE)
    return response


@app.exception_handler(StarletteHTTPException)
async def _http_errors(request: Request, exc: StarletteHTTPException):
    """Redirections (303) des dépendances web ; page d'erreur lisible pour un navigateur ; JSON pour l'API."""
    from fastapi.exception_handlers import http_exception_handler

    if exc.status_code == 303 and exc.headers and "Location" in exc.headers:
        return RedirectResponse(exc.headers["Location"], status_code=303)
    wants_html = "text/html" in request.headers.get("accept", "") and not request.url.path.startswith("/api/")
    if wants_html and exc.status_code in (401, 403, 404, 405, 429):
        with SessionLocal() as db:
            user = _web_user(request, db)
            return page(request, "error.html", user, status_code=exc.status_code, code=exc.status_code, noindex=True)
    return await http_exception_handler(request, exc)


def money(amount: float | None, currency: str) -> str:
    if not amount:
        return ""
    label = "FCFA" if currency in ("XOF", "XAF") else currency
    return f"{amount:,.0f} {label}".replace(",", " ")


templates.env.globals["money"] = money
templates.env.globals["RETENTION"] = __import__("app.privacy", fromlist=["RETENTION"]).RETENTION
# Liens venus des portails collectés : seulement http(s), jamais javascript: ou data:
templates.env.filters["http_url"] = lambda u: u if re.match(r"https?://", u or "", re.I) else ""


def _num(value: str) -> float | None:
    raw = (value or "").replace(" ", "").replace("\u00a0", "").replace(",", ".")
    try:
        v = float(raw) if raw else None
    except ValueError:
        return None
    return v if v is None or 0 <= v < 1e15 else None


def _intval(value: str) -> int | None:
    v = _num(value)
    return int(v) if v is not None and v < 1e6 else None


def safe_website(value: str) -> str:
    """Site web affiché comme lien : seulement une adresse https:// (ni javascript:, ni data:)."""
    value = (value or "").strip()[:300]
    return value if re.fullmatch(r"https://[^\s<>\"']+", value) else ""


def _list(value: str | list | None) -> list[str]:
    if isinstance(value, list):
        return [v.strip() for v in value if v and v.strip()]
    return [v.strip() for v in (value or "").replace(";", ",").split(",") if v.strip()]


# ----------------------------------------------------------------- Comptes ---

class SignupIn(BaseModel):
    company_name: str
    country: str
    email: EmailStr
    password: str
    full_name: str = ""
    language: str = "fr"
    sectors: list[str] = []
    keywords: list[str] = []
    target_countries: list[str] = []
    accept_terms: bool = False


DASHBOARD_VIEWS = ("ouverts", "suivis", "deposes", "clos", "ecartes", "tous")
PROFILE_ERRORS = ("plan_countries", "plan_world", "notify_email", "notify_whatsapp", "notify_telegram")


def clean_channels(db: Session, company: Company, email: str | None, whatsapp: str | None,
                   telegram: str | None) -> tuple[dict, str]:
    """Canaux d'alerte contrôlés : une seule adresse e-mail, un numéro WhatsApp au format international qui
    n'appartient pas déjà à une autre entreprise (l'assistant WhatsApp identifie l'entreprise par ce numéro),
    un identifiant Telegram numérique ou @nom. Renvoie (valeurs retenues, code d'erreur ou "")."""
    from .notify import single_address

    out: dict = {}
    if email is not None:
        if email.strip() and not single_address(email):
            return {}, "notify_email"
        out["notify_email"] = single_address(email)
    if whatsapp is not None:
        raw = whatsapp.strip()
        digits = "".join(ch for ch in raw if ch.isdigit())
        if raw and (not 8 <= len(digits) <= 15 or any(ch not in "+0123456789 .-()" for ch in raw)):
            return {}, "notify_whatsapp"
        if digits and db.scalar(select(Company.id).where(Company.whatsapp_digits == digits, Company.id != company.id)):
            return {}, "notify_whatsapp"
        out["notify_whatsapp"] = f"+{digits}" if digits else ""
    if telegram is not None:
        raw = telegram.strip()
        if raw and not re.fullmatch(r"-?\d{3,20}|@[A-Za-z0-9_]{5,32}", raw):
            return {}, "notify_telegram"
        out["notify_telegram_chat"] = raw
    return out, ""


def _signup(db: Session, data: SignupIn, bv: branding.BrandView | None = None) -> User:
    bv = bv or branding.view(branding.ensure_default_brand(db), db)
    feats, cov = bv.cfg.features, bv.cfg.coverage
    if not feats.signup_open:
        raise HTTPException(403, "Les inscriptions sont fermées / sign-ups are closed")
    if not is_known(data.country):
        raise HTTPException(400, "Pays inconnu / unknown country")
    if not is_african(data.country) and not feats.international:
        raise HTTPException(400, "Service réservé aux entreprises africaines / African companies only")
    problem = password_problem(data.password, str(data.email))
    if problem:
        raise HTTPException(400, problem)
    if db.scalar(select(User).where(User.email == data.email.lower())):
        raise HTTPException(409, "Un compte existe déjà avec cet e-mail / account already exists")
    african = is_african(data.country)
    default_lang = (COUNTRIES[data.country].lang if african else ("fr" if data.country in FRENCH_SPEAKING else "en"))
    lang = data.language if data.language in LANGS else ("fr" if default_lang == "fr" else "en")
    lang = bv.lang_ok(lang)
    wanted = [c for c in data.target_countries if c in COUNTRIES] or list(cov.default_countries) \
        or ([data.country] if african else [])
    targets = [c for c in wanted if bv.allows_country(c)]
    sectors = [s for s in (data.sectors or cov.default_sectors) if s in CATEGORIES]
    company = Company(
        name=data.company_name.strip()[:200], country=data.country, currency=currency_of(data.country), language=lang,
        sectors=sectors, keywords=[k[:60] for k in data.keywords[:30]], target_countries=targets,
        notify_email=data.email.lower(), brand_id=bv.id,
        accepted_terms_at=datetime.now(UTC) if data.accept_terms else None,
    )
    db.add(company)
    db.add(billing.start_trial(company, bv.cfg.pricing.trial_days, bv.cfg.pricing.trial_plan))
    # Jamais de droits d'administration par l'inscription : l'adresse n'est pas encore prouvée, et le premier
    # compte peut être créé par n'importe qui avant l'exploitant. L'administrateur est créé sur le serveur
    # (opportora create-admin, ou par install.sh).
    user = User(email=data.email.lower(), password_hash=hash_password(data.password), full_name=data.full_name[:200],
                company=company, is_admin=False, password_changed_at=datetime.now(UTC))
    db.add(user)
    db.commit()
    from .pipeline import backfill_company

    backfill_company(db, company)  # les marchés encore ouverts, sans attendre la prochaine veille
    return user


@app.post("/api/auth/signup")
def api_signup(data: SignupIn, request: Request, db: Session = Depends(get_db)):
    rate_limit(request, "signup", 10, 3600)
    user = _signup(db, data, current_brand(request))
    audit(db, "signup", request, user, user.email)
    return {"token": create_token(user), "company_id": user.company_id}


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    totp_code: str = ""
    device: str = ""


class LoginError(HTTPException):
    pass


_DUMMY_HASH = hash_password("compte-inexistant-" + "x" * 16)


def authenticate(db: Session, request: Request, email: str, password: str) -> User:
    """Vérifie le mot de passe avec limitation par IP et verrouillage temporaire par compte."""
    s = settings
    email = email.lower().strip()
    rate_limit(request, "login-ip", 30, 600)
    lock_key = f"login-fail:{email}"
    if limiter().count(lock_key, s.login_lock_minutes * 60) >= s.login_max_failures:
        audit(db, "login_locked", request, target=email)
        raise LoginError(429, "Compte temporairement verrouillé après plusieurs échecs / account temporarily locked")
    user = db.scalar(select(User).where(User.email == email))
    # même coût de calcul que le compte existe ou non (pas d'énumération des comptes par le temps de réponse)
    valid = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if not user or not valid:
        limiter().hit(lock_key, 10_000, s.login_lock_minutes * 60)
        audit(db, "login_failed", request, user, email)
        raise LoginError(401, "Identifiants incorrects / wrong e-mail or password")
    if user.company and user.company.suspended:
        audit(db, "login_suspended", request, user, email)
        raise LoginError(403, "Compte suspendu / account suspended")
    limiter().reset(lock_key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = datetime.now(UTC)
    db.commit()
    return user


def totp_accepts(request: Request, user: User, secret: str, code: str) -> bool:
    """Code de double authentification : limité par adresse IP et par compte (un essai réparti sur de nombreuses
    adresses reste borné), et à usage unique (un code intercepté ne peut pas resservir dans sa fenêtre)."""
    rate_limit(request, f"totp:{user.id}", 10, 600)
    if not limiter().hit(f"totp-user:{user.id}", 20, 900):
        raise LoginError(429, "Trop d'essais : réessayez dans quelques minutes / too many attempts")
    code = (code or "").replace(" ", "")
    if not verify_totp(secret, code):
        return False
    used = f"totp-used:{user.id}:{code}"
    if limiter().count(used, 120):
        return False
    limiter().hit(used, 1, 120)
    return True


def check_second_factor(db: Session, request: Request, user: User, code: str) -> None:
    if not user.totp_enabled:
        return
    if not totp_accepts(request, user, decrypt(user.totp_secret_enc), code):
        audit(db, "totp_failed", request, user)
        raise LoginError(401, "Code de double authentification requis ou invalide / 2FA code required or invalid")


@app.post("/api/auth/login")
def api_login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = authenticate(db, request, data.email, data.password)
    check_second_factor(db, request, user, data.totp_code)
    audit(db, "login", request, user, channel="api")
    return {"token": create_token(user)}


@app.post("/api/auth/token")
def api_token(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    """Connexion de l'application mobile : jeton d'accès court + jeton de rafraîchissement."""
    user = authenticate(db, request, data.email, data.password)
    check_second_factor(db, request, user, data.totp_code)
    audit(db, "login", request, user, channel="mobile", device=data.device)
    return {"access_token": auth.create_access_token(user), "token_type": "bearer",
            "expires_in": settings.access_minutes * 60,
            "refresh_token": auth.issue_refresh_token(db, user, device=data.device)}


class RefreshIn(BaseModel):
    refresh_token: str


@app.post("/api/auth/refresh")
def api_refresh(data: RefreshIn, request: Request, db: Session = Depends(get_db)):
    rate_limit(request, "refresh", 60, 600)
    user, new_refresh = auth.rotate_refresh_token(db, data.refresh_token)
    return {"access_token": auth.create_access_token(user), "token_type": "bearer",
            "expires_in": settings.access_minutes * 60, "refresh_token": new_refresh}


@app.post("/api/auth/logout")
def api_logout(data: RefreshIn, db: Session = Depends(get_db)):
    auth.revoke_refresh_token(db, data.refresh_token)
    return {"ok": True}


class DeviceIn(BaseModel):
    token: str
    platform: str = ""


@app.post("/api/devices")
def api_device_register(data: DeviceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from .models import DeviceToken

    if not data.token.startswith(("ExponentPushToken[", "ExpoPushToken[")) or len(data.token) > 200:
        raise HTTPException(400, "Jeton push invalide / invalid push token")
    dev = db.scalar(select(DeviceToken).where(DeviceToken.token == data.token))
    if dev:
        dev.user_id, dev.platform = user.id, data.platform[:20]
    else:
        db.add(DeviceToken(user_id=user.id, token=data.token, platform=data.platform[:20]))
    db.commit()
    return {"ok": True}


@app.delete("/api/devices")
def api_device_delete(token: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from .models import DeviceToken

    dev = db.scalar(select(DeviceToken).where(DeviceToken.token == token, DeviceToken.user_id == user.id))
    if dev:
        db.delete(dev)
        db.commit()
    return {"ok": True}


# ------------------------------------------------------------ Profil PME ---

PROFILE_FIELDS = ("id", "name", "country", "currency", "language", "sectors", "keywords", "excluded_keywords",
                  "target_countries", "min_amount", "max_amount", "notify_email", "notify_whatsapp",
                  "notify_telegram_chat", "scope", "open_to_partnership", "partnership_offer", "website", "is_foreign",
                  "annual_turnover", "years_in_business", "similar_contracts", "staff_count")


class ProfileIn(BaseModel):
    sectors: list[str] | None = None
    keywords: list[str] | None = None
    excluded_keywords: list[str] | None = None
    target_countries: list[str] | None = None
    min_amount: float | None = None
    max_amount: float | None = None
    language: str | None = None
    scope: str | None = None
    open_to_partnership: bool | None = None
    partnership_offer: str | None = None
    website: str | None = None
    notify_email: str | None = None
    notify_whatsapp: str | None = None
    notify_telegram_chat: str | None = None
    annual_turnover: float | None = None
    years_in_business: int | None = None
    similar_contracts: int | None = None
    staff_count: int | None = None


def _plan(company: Company) -> billing.Plan:
    return billing.PLANS.get(company.subscription.plan if company.subscription else "essentiel", billing.PLANS["essentiel"])


def _check_plan_limits(company: Company, countries: list[str], scope: str | None = None) -> None:
    plan = _plan(company)
    if plan.max_countries and len(countries) > plan.max_countries:
        raise HTTPException(402, f"Formule {plan.name} : {plan.max_countries} pays au maximum / max countries")
    if scope == "africa_world" and plan.code != "entreprise":
        raise HTTPException(402, "Les marchés hors d'Afrique sont inclus dans la formule Entreprise / Enterprise plan only")


@app.get("/api/me")
def api_me(user: User = Depends(current_user)):
    c, sub = user.company, user.company.subscription
    return {
        "user": {"email": user.email, "full_name": user.full_name, "is_admin": user.is_admin},
        "company": {k: getattr(c, k) for k in PROFILE_FIELDS},
        "subscription": {"plan": sub.plan, "status": sub.status, "until": sub.current_period_end} if sub else None,
    }


@app.put("/api/profile")
def api_profile(data: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(Company, user.company_id)
    patch = data.model_dump(exclude_unset=True)
    if "sectors" in patch:
        patch["sectors"] = [s for s in patch["sectors"] or [] if s in CATEGORIES]
    if "target_countries" in patch:
        patch["target_countries"] = [x for x in patch["target_countries"] or [] if x in COUNTRIES]
        _check_plan_limits(c, patch["target_countries"])
    if "language" in patch and patch["language"] not in LANGS:
        patch.pop("language")
    if "scope" in patch:
        if patch["scope"] not in ("africa", "africa_world"):
            patch.pop("scope")
        else:
            _check_plan_limits(c, patch.get("target_countries", c.target_countries), patch["scope"])
    channels, channel_error = clean_channels(db, c, patch.pop("notify_email", None), patch.pop("notify_whatsapp", None),
                                             patch.pop("notify_telegram_chat", None))
    if channel_error:
        raise HTTPException(400, channel_error)
    patch |= channels
    for key, limit in (("partnership_offer", 2000), ("keywords", 30), ("excluded_keywords", 30)):
        if patch.get(key) is not None:
            patch[key] = patch[key][:limit] if key == "partnership_offer" else [k[:60] for k in patch[key][:limit]]
    if "website" in patch:
        patch["website"] = safe_website(patch["website"] or "")
    for key in ("min_amount", "max_amount", "annual_turnover"):
        if patch.get(key) is not None and not 0 <= patch[key] < 1e15:
            patch[key] = None
    for key in ("years_in_business", "similar_contracts", "staff_count"):
        if patch.get(key) is not None and not 0 <= patch[key] < 1_000_000:
            patch[key] = None
    for k, v in patch.items():
        setattr(c, k, v)
    db.commit()
    from .pipeline import backfill_company

    return {"ok": True, "added": backfill_company(db, c)}


# -------------------------------------------------------- Appels d'offres ---

def checklist_for_company(t: Tender, company: Company) -> list[str]:
    items = list(t.checklist_for(company.language))
    if t.country != company.country:  # candidature depuis l'étranger
        items += [x for x in foreign_extras(company.language, t.local_partner) if x not in items]
    return items


def _tender_dict(t: Tender, lang: str, m: Match | None = None, company: Company | None = None) -> dict:
    d = {k: getattr(t, k) for k in ("id", "title", "reference", "buyer", "country", "zone", "url", "published_at",
                                    "deadline", "amount", "currency", "categories", "analysis_engine", "international",
                                    "local_partner")}
    d |= {"summary": t.summary_for(lang), "checklist": checklist_for_company(t, company) if company else t.checklist_for(lang)}
    if m:
        d |= {"score": m.score, "reasons": [reason_text(r, lang) for r in (m.reasons or [])], "status": m.status,
              "match_id": m.id, "checklist_done": m.checklist_done or []}
    return d


@app.get("/api/matches")
def api_matches(status: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Match).where(Match.company_id == user.company_id).order_by(Match.id.desc()).limit(200)
    if status:
        q = q.where(Match.status == status)
    return [_tender_dict(m.tender, user.company.language, m, user.company) for m in db.scalars(q)]


@app.patch("/api/matches/{match_id}")
def api_match_status(match_id: int, status: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = db.get(Match, match_id)
    if not m or m.company_id != user.company_id or status not in ("new", "saved", "applied", "dismissed"):
        raise HTTPException(404)
    m.status = status
    db.commit()
    return {"ok": True}


@app.get("/api/tenders/{tender_id}")
def api_tender(tender_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    t = db.get(Tender, tender_id)
    if not t or (not m and not user.is_admin):
        raise HTTPException(404)
    return _tender_dict(t, user.company.language, m, user.company)


# ------------------------------------------------- Partenaires (mise en relation) ---

MAX_REQUESTS_PER_DAY = 10


def partners_for(db: Session, company: Company, tender: Tender, limit: int = 6) -> list[Company]:
    """Entreprises volontaires (annuaire opt-in) utiles pour ce marché : même secteur, de préférence
    établies dans le pays du marché (partenaire local) ou, pour une PME africaine, à l'étranger (expertise)."""
    if _plan(company).code == "essentiel":
        return []
    query = select(Company).where(Company.open_to_partnership.is_(True), Company.id != company.id,
                                  Company.suspended.is_(False))
    bv = branding.brand_for_company(db, company)
    if not bv.cfg.features.partners:
        return []
    if bv.cfg.features.partner_scope == "brand":  # annuaire réservé aux entreprises de la même marque
        query = query.where(Company.brand_id == company.brand_id)
    candidates = [c for c in db.scalars(query).all() if can_contact(db, company, c)]
    wanted = set(tender.categories or []) | set(company.sectors or [])

    def rank(c: Company) -> tuple:
        overlap = len(wanted & set(c.sectors or []))
        local = c.country == tender.country
        complement = c.is_foreign != company.is_foreign  # un étranger cherche un local et inversement
        return (local, complement, overlap)

    scored = [c for c in candidates if wanted & set(c.sectors or []) and (c.country == tender.country or c.is_foreign != company.is_foreign)]
    return sorted(scored, key=rank, reverse=True)[:limit]


class PartnerRequestIn(BaseModel):
    to_company_id: int
    tender_id: int | None = None
    message: str = ""


def can_contact(db: Session, company: Company, target: Company | None) -> bool:
    """Mêmes règles que l'annuaire : entreprise volontaire, active, et visible depuis la marque du demandeur
    (annuaire propre à la marque, ou mise en relation désactivée par la marque de l'une ou l'autre)."""
    if not target or not target.open_to_partnership or target.suspended or target.id == company.id:
        return False
    mine, theirs = branding.brand_for_company(db, company), branding.brand_for_company(db, target)
    if not (mine.cfg.features.partners and theirs.cfg.features.partners):
        return False
    if "brand" in (mine.cfg.features.partner_scope, theirs.cfg.features.partner_scope):
        return company.brand_id == target.brand_id
    return True


def _request_partner(db: Session, user: User, data: PartnerRequestIn) -> PartnerRequest:
    target = db.get(Company, data.to_company_id)
    if not can_contact(db, user.company, target):
        raise HTTPException(404, "Partenaire introuvable / partner not found")
    if data.tender_id is not None and not db.scalar(select(Match.id).where(
            Match.company_id == user.company_id, Match.tender_id == data.tender_id)):
        raise HTTPException(404, "Appel d'offres introuvable / tender not found")
    if _plan(user.company).code == "essentiel":
        raise HTTPException(402, "Mise en relation incluse à partir de la formule Pro / Pro plan and above")
    since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = db.scalar(select(func.count(PartnerRequest.id)).where(
        PartnerRequest.from_company_id == user.company_id, PartnerRequest.created_at >= since))
    if sent_today >= MAX_REQUESTS_PER_DAY:
        raise HTTPException(429, "Limite quotidienne de demandes atteinte / daily limit reached")
    exists = db.scalar(select(PartnerRequest).where(PartnerRequest.from_company_id == user.company_id,
                                                    PartnerRequest.to_company_id == target.id,
                                                    PartnerRequest.tender_id == data.tender_id))
    if exists:
        return exists
    req = PartnerRequest(from_company_id=user.company_id, to_company_id=target.id, tender_id=data.tender_id,
                         message=data.message.strip()[:2000])
    db.add(req)
    db.commit()
    tender = db.get(Tender, data.tender_id) if data.tender_id else None
    try:
        send_partner_request(user.company, user, target, tender, req.message)
    except Exception:  # noqa: BLE001 - la demande reste enregistrée et visible dans l'espace du destinataire
        log.exception("envoi de la demande de partenariat %s", req.id)
    return req


@app.get("/api/partners")
def api_partners(tender_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tender = db.get(Tender, tender_id)
    if not tender:
        raise HTTPException(404)
    return [{"id": c.id, "name": c.name, "country": c.country, "sectors": c.sectors, "offer": c.partnership_offer,
             "website": c.website} for c in partners_for(db, user.company, tender)]


@app.post("/api/partners/request")
def api_partner_request(data: PartnerRequestIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    req = _request_partner(db, user, data)
    return {"id": req.id, "status": req.status}


# ------------------------------------------------------------ Facturation ---

@app.get("/api/plans")
def api_plans(request: Request, country: str = "CI"):
    bv = current_brand(request)
    out = []
    for p in billing.plans_for(bv):
        amount, cur = billing.price_for(p, country if is_known(country) else "CI", bv)
        out.append({"code": p.code, "name": p.name, "amount": amount, "currency": cur, "features": p.features,
                    "features_en": p.features_en, "max_countries": p.max_countries})
    return out


async def _checkout(user: User, plan: str, db: Session) -> tuple[Payment, str]:
    if plan not in billing.PLANS:
        raise HTTPException(400, "Formule inconnue / unknown plan")
    bv = branding.brand_for_company(db, user.company)
    try:
        payment, url = await billing.create_checkout(user.company, plan, user.email, bv)
    except ValueError as exc:
        raise HTTPException(400, "Formule non proposée / plan not offered") from exc
    db.add(payment)
    db.commit()
    return payment, url


@app.post("/api/billing/checkout")
async def api_checkout(plan: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    payment, url = await _checkout(user, plan, db)
    return {"payment_url": url, "transaction_id": payment.transaction_id, "provider": payment.provider}


def _settle(db: Session, payment: Payment | None, ok: bool, failed: bool = False) -> None:
    if not payment:
        return
    if ok and payment.status != "paid":
        payment.status = "paid"
        billing.activate(db.get(Company, payment.company_id).subscription, payment.plan)
        audit(db, "payment_paid", target=payment.transaction_id, amount=payment.amount, currency=payment.currency,
              provider=payment.provider, company_id=payment.company_id)
    elif failed and payment.status == "pending":
        payment.status = "failed"
    db.commit()


def _payment(db: Session, transaction_id: str) -> Payment | None:
    return db.scalar(select(Payment).where(Payment.transaction_id == transaction_id))


@app.post("/api/billing/cinetpay/notify")
async def cinetpay_notify(request: Request, db: Session = Depends(get_db)):
    form = dict(await request.form())
    payment = _payment(db, form.get("cpm_trans_id", ""))
    if not payment:
        raise HTTPException(404)
    if settings.cinetpay_secret_key and not billing.verify_cinetpay_token(form, request.headers.get("x-token", "")):
        raise HTTPException(401, "Signature invalide")
    status = await billing.cinetpay_status(payment.transaction_id)  # toujours confirmer auprès de CinetPay
    _settle(db, payment, status == "ACCEPTED", status in ("REFUSED", "CANCELED"))
    return {"ok": True}


@app.post("/api/billing/paystack/webhook")
async def paystack_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    if not billing.verify_paystack_signature(body, request.headers.get("x-paystack-signature", "")):
        raise HTTPException(401, "Signature invalide")
    event = await request.json()
    ref = (event.get("data") or {}).get("reference", "")
    if event.get("event") == "charge.success":
        _settle(db, _payment(db, ref), await billing.paystack_status(ref) == "success")
    return {"ok": True}


@app.post("/api/billing/stripe/webhook")
@app.post("/api/billing/stripe/webhook/{brand_slug}")
async def stripe_webhook(request: Request, brand_slug: str = "", db: Session = Depends(get_db)):
    """Webhook Stripe de la plateforme, ou d'une marque qui encaisse sur son propre compte Stripe."""
    body = await request.body()
    secret, brand = None, None
    if brand_slug:
        brand = db.scalar(select(branding.Brand).where(branding.Brand.slug == brand_slug))
        if brand is None:
            raise HTTPException(404)
        secret = decrypt(branding.load_config(brand).payments.stripe_webhook_secret_enc) or "\x00invalide"
    if not billing.verify_stripe_signature(body, request.headers.get("stripe-signature", ""), secret=secret):
        raise HTTPException(401, "Signature invalide")
    event = await request.json()
    obj = (event.get("data") or {}).get("object") or {}
    kind = event.get("type", "")
    # completed : payé tout de suite (carte) ; async_payment_succeeded : prélèvement ou virement confirmé plus tard.
    # Une session « completed » encore impayée attend son événement asynchrone. Échec ou expiration : paiement échoué.
    if kind in STRIPE_EVENTS:
        payment = _payment(db, obj.get("client_reference_id", ""))
        if payment and not stripe_event_matches(db, payment, obj, brand):
            audit(db, "payment_mismatch", request, target=payment.transaction_id, brand=brand_slug or "plateforme")
        elif payment:
            paid = kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded") \
                and obj.get("payment_status") in ("paid", "no_payment_required")
            failed = kind in ("checkout.session.async_payment_failed", "checkout.session.expired")
            _settle(db, payment, paid, failed)
    return {"ok": True}


STRIPE_EVENTS = ("checkout.session.completed", "checkout.session.async_payment_succeeded",
                 "checkout.session.async_payment_failed", "checkout.session.expired")


def stripe_event_matches(db: Session, payment: Payment, obj: dict, brand) -> bool:
    """Un paiement n'est validé que par le compte Stripe qui l'a encaissé (plateforme ou marque), et pour le
    montant et la monnaie attendus : le secret de webhook d'une marque ne peut pas valider un autre paiement."""
    payer_brand = db.get(branding.Brand, payment.brand_id) if payment.brand_id else None
    own = payer_brand is not None and branding.load_config(payer_brand).payments.mode == "own_stripe" \
        and bool(branding.load_config(payer_brand).payments.stripe_secret_enc)
    if brand is not None and (not own or payer_brand.id != brand.id):
        return False
    if brand is None and own:
        return False
    if payment.provider != "stripe" or str(obj.get("currency", "")).upper() != payment.currency.upper():
        return False
    return obj.get("amount_total") == billing.stripe_amount(payment.amount, payment.currency)


# ---------------------------------------------------------- Administration ---

@app.post("/api/admin/run")
async def api_admin_run(background: BackgroundTasks, send: bool = True, sources: str = "", _: User = Depends(admin_user)):
    from .pipeline import run_daily

    background.add_task(run_daily, _list(sources) or None, send)
    return {"started": True}


@app.get("/api/admin/stats")
def api_admin_stats(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    per_country = dict(db.execute(select(Tender.country, func.count(Tender.id)).group_by(Tender.country)).all())
    return {
        "companies": db.scalar(select(func.count(Company.id))),
        "tenders": db.scalar(select(func.count(Tender.id))),
        "tenders_per_country": per_country,
        "matches": db.scalar(select(func.count(Match.id))),
        "paid_payments": db.scalar(select(func.count(Payment.id)).where(Payment.status == "paid")),
        "last_runs": [{"at": r.started_at, "stats": r.stats, "errors": r.errors[:10]}
                      for r in db.scalars(select(Run).order_by(Run.id.desc()).limit(5))],
        "sources": [{k: getattr(s, k) for k in ("id", "name", "country", "zone", "url", "engine", "verified", "enabled")}
                    for s in load_sources(include_disabled=True)],
    }


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "time": datetime.now(UTC).isoformat()}


# ------------------------------------------------------------- Pages web ---

def _web_user(request: Request, db: Session) -> User | None:
    try:
        return current_user(request, db, None)
    except HTTPException:
        return None


def _login_response(user: User) -> RedirectResponse:
    r = RedirectResponse("/app", status_code=303)
    r.set_cookie(session_cookie_name(), auth.create_session_token(user), httponly=True, samesite="lax",
                 max_age=settings.session_hours * 3600, secure=settings.base_url.startswith("https"), path="/")
    r.delete_cookie("opp_2fa")
    return r


@app.get("/", response_class=HTMLResponse)
def web_home(request: Request, db: Session = Depends(get_db)):
    return page(request, "landing.html", _web_user(request, db))


@app.get("/inscription", response_class=HTMLResponse)
@app.get("/signup", response_class=HTMLResponse)
def web_signup_form(request: Request):
    return page(request, "signup.html", error=None)


@app.post("/inscription", dependencies=CSRF)
@app.post("/signup", dependencies=CSRF)
def web_signup(request: Request, company_name: str = Form(...), country: str = Form(...), email: str = Form(...),
               password: str = Form(...), full_name: str = Form(""), language: str = Form(""),
               sectors: list[str] = Form([]), keywords: str = Form(""), accept_terms: str = Form(""),
               db: Session = Depends(get_db)):
    rate_limit(request, "signup", 10, 3600)
    bv = current_brand(request)
    form = {"company_name": company_name, "country": country, "email": email, "full_name": full_name,
            "sectors": sectors, "keywords": keywords}
    if not accept_terms:
        return page(request, "signup.html", error="terms_required", form=form, status_code=400)
    try:
        user = _signup(db, SignupIn(company_name=company_name, country=country, email=email, password=password,
                                    full_name=full_name, language=language or detect_lang(request, None, bv),
                                    sectors=sectors, keywords=_list(keywords), accept_terms=True), bv)
    except HTTPException as exc:
        return page(request, "signup.html", error=exc.detail, form=form, status_code=400)
    except ValueError:
        return page(request, "signup.html", error="email_invalid", form=form, status_code=400)
    audit(db, "signup", request, user, user.email)
    return _login_response(user)


@app.get("/connexion", response_class=HTMLResponse)
@app.get("/login", response_class=HTMLResponse)
def web_login_form(request: Request):
    return page(request, "login.html", error=None)


@app.post("/connexion", dependencies=CSRF)
@app.post("/login", dependencies=CSRF)
def web_login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    try:
        user = authenticate(db, request, email, password)
    except LoginError as exc:
        return page(request, "login.html", error=exc.detail)
    if user.totp_enabled:
        r = RedirectResponse("/connexion/2fa", status_code=303)
        r.set_cookie("opp_2fa", auth.create_pending_2fa_token(user), httponly=True, samesite="strict", max_age=300,
                     secure=settings.base_url.startswith("https"))
        return r
    audit(db, "login", request, user, channel="web")
    return _login_response(user)


@app.get("/connexion/2fa", response_class=HTMLResponse)
def web_2fa_form(request: Request):
    return page(request, "login_2fa.html", error=None)


@app.post("/connexion/2fa", dependencies=CSRF)
def web_2fa(request: Request, code: str = Form(...), db: Session = Depends(get_db)):
    try:
        user = auth.user_from_token(db, request.cookies.get("opp_2fa", ""), "2fa")
        check_second_factor(db, request, user, code)
    except HTTPException as exc:
        return page(request, "login_2fa.html", error=exc.detail)
    audit(db, "login", request, user, channel="web", second_factor=True)
    return _login_response(user)


@app.get("/mot-de-passe-oublie", response_class=HTMLResponse)
def web_forgot_form(request: Request):
    return page(request, "forgot.html", sent=False)


@app.post("/mot-de-passe-oublie", dependencies=CSRF)
def web_forgot(request: Request, email: str = Form(...), db: Session = Depends(get_db)):
    rate_limit(request, "forgot", 5, 3600)
    user = db.scalar(select(User).where(User.email == email.lower().strip()))
    if user and not (user.company and user.company.suspended):
        from .notify import send_password_reset

        send_password_reset(user, auth.create_reset_token(user))
        audit(db, "password_reset_requested", request, user)
    return page(request, "forgot.html", sent=True)  # même réponse que le compte existe ou non


@app.get("/reinitialiser", response_class=HTMLResponse)
def web_reset_form(request: Request, token: str = ""):
    return page(request, "reset.html", token=token, error=None)


@app.post("/reinitialiser", dependencies=CSRF)
def web_reset(request: Request, token: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    rate_limit(request, "reset", 10, 3600)
    try:
        user = auth.user_from_token(db, token, "reset")
    except HTTPException as exc:
        return page(request, "reset.html", token="", error=exc.detail)
    problem = password_problem(password, user.email)
    if problem:
        return page(request, "reset.html", token=token, error=problem)
    user.password_hash, user.password_changed_at = hash_password(password), datetime.now(UTC)
    auth.revoke_all_sessions(db, user)
    audit(db, "password_reset", request, user)
    return RedirectResponse("/connexion?reset=1", status_code=303)


@app.post("/deconnexion", dependencies=CSRF)
def web_logout(request: Request, db: Session = Depends(get_db)):
    auth.revoke_session_token(db, request.cookies.get(session_cookie_name(), ""))
    r = RedirectResponse("/", status_code=303)
    r.delete_cookie(session_cookie_name(), path="/", secure=settings.base_url.startswith("https"), httponly=True,
                    samesite="lax")
    return r


@app.get("/app", response_class=HTMLResponse)
def web_dashboard(request: Request, db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    params = request.query_params
    view = params.get("vue", "ouverts")
    view = view if view in DASHBOARD_VIEWS else "ouverts"
    sort = params.get("tri", "echeance")
    country = params.get("pays", "")
    q = select(Match).join(Tender).where(Match.company_id == user.company_id)
    now = datetime.now(UTC)
    if view == "ouverts":
        q = q.where(Match.status.in_(("new", "saved")), (Tender.deadline.is_(None)) | (Tender.deadline >= now))
    elif view == "suivis":
        q = q.where(Match.status == "saved")
    elif view == "deposes":
        q = q.where(Match.status == "applied")
    elif view == "ecartes":
        q = q.where(Match.status == "dismissed")
    elif view == "clos":
        q = q.where(Match.status != "dismissed", Tender.deadline < now)
    if country in COUNTRIES:
        q = q.where(Tender.country == country)
    order = {"pertinence": (Match.score.desc(), Match.id.desc()), "recents": (Match.id.desc(),)}.get(
        sort, (Tender.deadline.is_(None), Tender.deadline.asc(), Match.score.desc()))
    matches = list(db.scalars(q.order_by(*order).limit(200)))
    from . import gonogo

    verdicts = {m.id: gonogo.evaluate(user.company, m.tender, gonogo.tender_requirements(m.tender), None,
                                      gonogo.days_until(m.tender.deadline)).decision for m in matches}
    db.commit()
    base = select(func.count(Match.id)).join(Tender).where(Match.company_id == user.company_id)
    counts = {
        "ouverts": db.scalar(base.where(Match.status.in_(("new", "saved")),
                                        (Tender.deadline.is_(None)) | (Tender.deadline >= now))) or 0,
        "suivis": db.scalar(base.where(Match.status == "saved")) or 0,
        "deposes": db.scalar(base.where(Match.status == "applied")) or 0,
        "urgent": db.scalar(base.where(Match.status.in_(("new", "saved")), Tender.deadline >= now,
                                       Tender.deadline <= now + timedelta(days=7))) or 0,
    }
    countries = sorted({c for c in db.scalars(select(Tender.country).join(Match).where(
        Match.company_id == user.company_id).distinct()) if c in COUNTRIES})
    return page(request, "dashboard.html", user, company=user.company, matches=matches, view=view, sort=sort,
                country=country, countries=countries, counts=counts, now=now, active=billing.is_active(user.company),
                verdicts=verdicts)


@app.get("/app/ao/{tender_id}", response_class=HTMLResponse)
def web_tender(tender_id: int, request: Request, db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    m = db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    tender = db.get(Tender, tender_id)
    if not tender or (not m and not user.is_admin):
        raise HTTPException(404)
    from . import vault

    checklist = checklist_for_company(tender, user.company)
    statuses = vault.checklist_status(vault.documents(db, user.company_id), checklist, tender.deadline)
    from . import gonogo
    from .web_gonogo import verdict_for

    verdict, dossier = verdict_for(db, user.company, tender) if m else (None, None)
    from . import awards

    bench = awards.benchmark(db, tender) if _plan(user.company).code != "essentiel" else None
    from .web_bonds import bond_context

    bond = bond_context(db, user.company, tender, verdict.requirements) if verdict else None
    from . import drafting
    from .models import Consortium, ConsortiumMember
    from .web_drafting import drafts_for

    has_consortium = db.scalar(select(Consortium.id).join(ConsortiumMember).where(
        Consortium.tender_id == tender.id, ConsortiumMember.company_id == user.company_id)) is not None
    db.commit()  # critères de l'avis mis en cache
    return page(request, "tender.html", user, tender=tender, match=m, checklist=checklist, statuses=statuses,
                verdict=verdict, dossier=dossier, criterion_text=gonogo.criterion_text, bench=bench, bond=bond,
                draft_kinds=drafting.KINDS, drafts=drafts_for(db, user, tender.id), has_consortium=has_consortium,
                dossier_error=request.query_params.get("dossier") == "erreur",
                auto_ready=vault.ready_indexes(statuses), kind_label=vault.kind_label,
                partners=partners_for(db, user.company, tender), sent=request.query_params.get("sent"),
                plan=_plan(user.company))


@app.post("/app/ao/{tender_id}/partenaire", dependencies=CSRF)
def web_partner_request(tender_id: int, request: Request, to_company_id: int = Form(...), message: str = Form(""),
                        db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    try:
        _request_partner(db, user, PartnerRequestIn(to_company_id=to_company_id, tender_id=tender_id, message=message))
    except HTTPException as exc:
        return RedirectResponse(f"/app/ao/{tender_id}?sent=0&e={exc.status_code}", status_code=303)
    return RedirectResponse(f"/app/ao/{tender_id}?sent=1", status_code=303)


@app.get("/app/partenaires", response_class=HTMLResponse)
def web_partners(request: Request, db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    received = db.scalars(select(PartnerRequest).where(PartnerRequest.to_company_id == user.company_id)
                          .order_by(PartnerRequest.id.desc()).limit(100)).all()
    sent = db.scalars(select(PartnerRequest).where(PartnerRequest.from_company_id == user.company_id)
                      .order_by(PartnerRequest.id.desc()).limit(100)).all()
    return page(request, "partners.html", user, company=user.company, received=received, sent=sent)


@app.post("/app/ao/{tender_id}/piece", dependencies=CSRF)
def web_checklist_toggle(tender_id: int, request: Request, item: int = Form(...), done: str = Form(""),
                         db: Session = Depends(get_db)):
    """Coche ou décoche une pièce du dossier (fonctionne sans JavaScript ; app.js l'envoie en arrière-plan)."""
    user = _web_user(request, db)
    if not user:
        raise HTTPException(401)
    m = db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    if m is None or not 0 <= item < 200:
        raise HTTPException(404)
    items = set(m.checklist_done or [])
    items.add(item) if done else items.discard(item)
    m.checklist_done = sorted(items)
    if m.status == "new" and items:
        m.status = "saved"  # préparer le dossier, c'est suivre le marché
    db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        from . import vault

        checklist = checklist_for_company(m.tender, user.company)
        auto = vault.ready_indexes(vault.checklist_status(vault.documents(db, user.company_id), checklist, m.tender.deadline))
        return {"done": len(items | auto), "total": len(checklist)}
    return RedirectResponse(f"/app/ao/{tender_id}#dossier", status_code=303)


@app.post("/app/ao/{tender_id}/statut", dependencies=CSRF)
def web_tender_status(tender_id: int, request: Request, status: str = Form(...), db: Session = Depends(get_db)):
    user = _web_user(request, db)
    m = user and db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    if m and status in ("new", "saved", "applied", "dismissed"):
        m.status = status
        db.commit()
    return RedirectResponse("/app" if status == "dismissed" else f"/app/ao/{tender_id}", status_code=303)


@app.get("/app/profil", response_class=HTMLResponse)
def web_profile_form(request: Request, db: Session = Depends(get_db), saved: bool = False, error: str = "",
                     added: int = 0):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    error = error if error in PROFILE_ERRORS else ""  # jamais de texte libre venu de l'adresse
    regions = {COUNTRIES[c].region for c in user.company.target_countries if c in COUNTRIES}
    bv = current_brand(request, user)
    return page(request, "profile.html", user, company=user.company, saved=saved, error=error, open_regions=regions,
                added=max(0, added), allowed=bv.cfg.coverage.allowed_countries)


@app.post("/app/profil", dependencies=CSRF)
def web_profile(request: Request, sectors: list[str] = Form([]), target_countries: list[str] = Form([]),
                keywords: str = Form(""), excluded_keywords: str = Form(""), min_amount: str = Form(""),
                max_amount: str = Form(""), language: str = Form("fr"), scope: str = Form("africa"),
                open_to_partnership: str = Form(""), partnership_offer: str = Form(""), website: str = Form(""),
                annual_turnover: str = Form(""), years_in_business: str = Form(""), similar_contracts: str = Form(""),
                staff_count: str = Form(""), notify_email: str = Form(""),
                notify_whatsapp: str = Form(""), notify_telegram_chat: str = Form(""), db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    c = db.get(Company, user.company_id)
    bv = branding.brand_for_company(db, c)
    countries = [x for x in target_countries if x in COUNTRIES and bv.allows_country(x)]
    scope = scope if scope in ("africa", "africa_world") else "africa"
    if scope == "africa_world" and not bv.cfg.features.international:
        scope = "africa"
    try:
        _check_plan_limits(c, countries, scope)
    except HTTPException as exc:
        code = "plan_world" if scope == "africa_world" and "monde" in str(exc.detail).lower() else "plan_countries"
        return RedirectResponse(f"/app/profil?error={code}", status_code=303)
    c.sectors = [s for s in sectors if s in CATEGORIES]
    c.target_countries = countries
    c.keywords, c.excluded_keywords = _list(keywords), _list(excluded_keywords)
    c.min_amount, c.max_amount = _num(min_amount), _num(max_amount)
    c.language = language if language in LANGS else c.language
    c.scope = scope
    c.open_to_partnership = bool(open_to_partnership)
    channels, channel_error = clean_channels(db, c, notify_email, notify_whatsapp, notify_telegram_chat)
    if channel_error:
        db.rollback()
        return RedirectResponse(f"/app/profil?error={channel_error}", status_code=303)
    c.partnership_offer, c.website = partnership_offer.strip()[:2000], safe_website(website)
    for k, v in channels.items():
        setattr(c, k, v)
    c.annual_turnover = _num(annual_turnover)
    c.years_in_business, c.similar_contracts, c.staff_count = (
        _intval(years_in_business), _intval(similar_contracts), _intval(staff_count))
    db.commit()
    from .pipeline import backfill_company

    added = backfill_company(db, c)  # le nouveau profil s'applique aussi aux marchés déjà ouverts
    return RedirectResponse(f"/app/profil?saved=1&added={added}", status_code=303)


@app.get("/app/abonnement", response_class=HTMLResponse)
def web_billing(request: Request, db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    payments = list(db.scalars(select(Payment).where(Payment.company_id == user.company_id).order_by(Payment.id.desc())))
    bv = branding.brand_for_company(db, user.company)
    return page(request, "billing.html", user, company=user.company, sub=user.company.subscription,
                payments=payments, active=billing.is_active(user.company), plans=billing.plans_for(bv), pricing_brand=bv)


@app.post("/app/abonnement", dependencies=CSRF)
async def web_checkout(request: Request, plan: str = Form(...), db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user or plan not in billing.PLANS:
        return RedirectResponse("/connexion", status_code=303)
    _, url = await _checkout(user, plan, db)
    return RedirectResponse(url, status_code=303)


# ------------------------------------------------------------------ Pages légales ---

LEGAL_PAGES = {"mentions-legales": ("mentions", "Mentions légales"), "cgu": ("cgu", "Conditions générales d'utilisation"),
               "confidentialite": ("confidentialite", "Politique de confidentialité")}


LEGAL_TITLES_EN = {"mentions": "Legal notice", "cgu": "Terms of use", "confidentialite": "Privacy policy"}


@app.get("/mentions-legales", response_class=HTMLResponse)
@app.get("/cgu", response_class=HTMLResponse)
@app.get("/confidentialite", response_class=HTMLResponse)
def web_legal(request: Request, db: Session = Depends(get_db)):
    key, title = LEGAL_PAGES[request.url.path.strip("/")]
    user = _web_user(request, db)
    if detect_lang(request, user, current_brand(request, user)) == "en":
        title = LEGAL_TITLES_EN[key]
    return page(request, "legal.html", user, page=key, title=title, updated="13/12/2026")


# ------------------------------------------------------------ Sécurité du compte ---

@app.get("/app/securite", response_class=HTMLResponse)
def web_security(request: Request, db: Session = Depends(get_db), msg: str = "", error: str = ""):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    setup = None
    if not user.totp_enabled:
        secret = decrypt(user.totp_secret_enc) if user.totp_secret_enc else ""
        if not secret:
            secret = new_totp_secret()
            user.totp_secret_enc = encrypt(secret)
            db.commit()
        uri = totp_uri(secret, user.email, current_brand(request, user).name)
        setup = {"secret": secret, "qr": qr_svg(uri)}
    return page(request, "security.html", user, setup=setup, msg=msg, error=error)


@app.post("/app/securite/2fa", dependencies=CSRF)
def web_security_2fa(request: Request, code: str = Form(...), action: str = Form("enable"), db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    try:
        accepted = totp_accepts(request, user, decrypt(user.totp_secret_enc), code)
    except HTTPException:
        accepted = False
    if not accepted:
        return RedirectResponse("/app/securite?error=code", status_code=303)
    if action == "disable":
        user.totp_enabled, user.totp_secret_enc = False, ""
        audit(db, "totp_disabled", request, user)
    else:
        user.totp_enabled = True
        audit(db, "totp_enabled", request, user)
    auth.revoke_all_sessions(db, user)
    return _login_response(user)


@app.post("/app/securite/mot-de-passe", dependencies=CSRF)
def web_change_password(request: Request, current: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    rate_limit(request, f"pwchange:{user.id}", 10, 3600)
    if not verify_password(current, user.password_hash):
        audit(db, "password_change_failed", request, user)
        return RedirectResponse("/app/securite?error=current", status_code=303)
    problem = password_problem(password, user.email)
    if problem:
        return RedirectResponse("/app/securite?error=weak", status_code=303)
    user.password_hash, user.password_changed_at = hash_password(password), datetime.now(UTC)
    auth.revoke_all_sessions(db, user)
    audit(db, "password_changed", request, user)
    return _login_response(user)


@app.post("/app/securite/deconnexion-partout", dependencies=CSRF)
def web_logout_everywhere(request: Request, db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if user:
        auth.revoke_all_sessions(db, user)
        audit(db, "logout_everywhere", request, user)
    r = RedirectResponse("/connexion", status_code=303)
    r.delete_cookie(session_cookie_name(), path="/", secure=settings.base_url.startswith("https"), httponly=True,
                    samesite="lax")
    return r


from .admin import router as admin_router  # noqa: E402  (après la définition de page())
from .admin_brands import router as admin_brands_router  # noqa: E402
from .brand_routes import router as brand_router  # noqa: E402

app.include_router(admin_router)
app.include_router(admin_brands_router)
app.include_router(brand_router)

from .web_gonogo import api as gonogo_api  # noqa: E402
from .web_gonogo import router as gonogo_router  # noqa: E402
from .web_vault import api as vault_api  # noqa: E402
from .web_vault import router as vault_router  # noqa: E402

app.include_router(vault_router)
app.include_router(vault_api)
app.include_router(gonogo_router)
app.include_router(gonogo_api)

from .web_awards import api as awards_api  # noqa: E402
from .web_awards import router as awards_router  # noqa: E402
from .web_bonds import router as bonds_router  # noqa: E402
from .web_consortia import router as consortia_router  # noqa: E402
from .web_drafting import router as drafting_router  # noqa: E402
from .web_plans import api as plans_api  # noqa: E402
from .web_plans import router as plans_router  # noqa: E402
from .whatsapp_bot import router as whatsapp_router  # noqa: E402

app.include_router(whatsapp_router)
app.include_router(plans_router)
app.include_router(plans_api)
app.include_router(awards_router)
app.include_router(awards_api)
app.include_router(bonds_router)
app.include_router(consortia_router)
app.include_router(drafting_router)


@app.post("/app/securite/supprimer-compte", dependencies=CSRF)
def web_delete_account(request: Request, password: str = Form(...), confirm: str = Form(""), db: Session = Depends(get_db)):
    """Suppression du compte par l'utilisateur (exigence des stores et des lois sur les données personnelles).
    Dernier utilisateur de l'entreprise : les données de l'entreprise sont effacées ; les paiements sont
    conservés pour la comptabilité, sans lien avec une personne."""
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    rate_limit(request, f"delete:{user.id}", 5, 3600)
    if confirm.strip().upper() not in ("SUPPRIMER", "DELETE") or not verify_password(password, user.password_hash):
        return RedirectResponse("/app/securite?error=delete", status_code=303)
    delete_user_account(db, user, request)
    r = RedirectResponse("/?compte=supprime", status_code=303)
    r.delete_cookie(session_cookie_name(), path="/", secure=settings.base_url.startswith("https"), httponly=True,
                    samesite="lax")
    return r


@app.post("/app/securite/export", dependencies=CSRF)
def web_export_data(request: Request, password: str = Form(...), db: Session = Depends(get_db)):
    """Droit d'accès et de portabilité : les données de l'entreprise en JSON (mot de passe redemandé)."""
    from . import privacy

    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    rate_limit(request, f"export:{user.id}", 5, 3600)
    if not verify_password(password, user.password_hash):
        audit(db, "data_export_refused", request, user)
        return RedirectResponse("/app/securite?error=export", status_code=303)
    data = privacy.export_company(db, user)
    audit(db, "data_export", request, user, target=f"company:{user.company_id}")
    name = f"opportora-donnees-{datetime.now(UTC):%Y%m%d}.json"
    return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


def company_data_models() -> list:
    """Tables dont chaque ligne appartient à une entreprise et disparaît avec elle."""
    from .models import BondRequest, CompanyDocument, ConsortiumMember, ConsortiumMessage, Draft, PlanMatch, TenderDossier, WaMessage

    return [CompanyDocument, TenderDossier, WaMessage, PlanMatch, BondRequest, ConsortiumMessage, ConsortiumMember, Draft]


def delete_user_account(db: Session, user: User, request: Request | None = None) -> None:
    from sqlalchemy import delete, or_

    from .models import DeviceToken, RefreshToken, Subscription

    company = db.get(Company, user.company_id)
    audit(db, "account_deleted", request, user, target=f"company:{company.id}")
    others = db.scalar(select(func.count(User.id)).where(User.company_id == company.id, User.id != user.id))
    db.execute(delete(DeviceToken).where(DeviceToken.user_id == user.id))
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    from sqlalchemy import update

    from .models import CompanyDocument

    db.execute(update(CompanyDocument).where(CompanyDocument.uploaded_by == user.id).values(uploaded_by=None))
    db.delete(user)
    if not others:
        from .models import Consortium

        for model in company_data_models():  # données propres à l'entreprise (coffre-fort, dossiers…)
            db.execute(delete(model).where(model.company_id == company.id))
        for c in db.scalars(select(Consortium).where(Consortium.lead_company_id == company.id)).all():
            db.delete(c)  # groupements menés par l'entreprise
        db.execute(delete(Match).where(Match.company_id == company.id))
        db.execute(delete(PartnerRequest).where(or_(PartnerRequest.from_company_id == company.id,
                                                    PartnerRequest.to_company_id == company.id)))
        db.execute(delete(Subscription).where(Subscription.company_id == company.id))
        company.name, company.notify_email, company.notify_whatsapp, company.notify_telegram_chat = "(supprimée)", "", "", ""
        company.keywords, company.excluded_keywords, company.sectors, company.target_countries = [], [], [], []
        company.partnership_offer, company.website, company.open_to_partnership, company.suspended = "", "", False, True
        company.rccm = ""
    db.commit()
