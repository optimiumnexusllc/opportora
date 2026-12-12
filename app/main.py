"""Application web + API de SikaTenders (FastAPI)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import billing
from .auth import admin_user, create_token, current_user, hash_password, verify_password
from .config import BASE_DIR, get_settings
from .countries import COUNTRIES, REGIONS
from .db import get_db, init_db
from .engines.analyzers import CATEGORIES
from .engines.base import load_sources
from .i18n import LANGS, SECTORS, sector_label, translator
from .models import Company, Match, Payment, Run, Tender, User

log = logging.getLogger("sikatenders")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    if settings.environment == "production":
        if "change-me" in settings.secret_key or len(settings.secret_key) < 32:
            raise RuntimeError("SIKA_SECRET_KEY doit être une chaîne aléatoire d'au moins 32 caractères")
    else:
        init_db()  # en production, le schéma est géré par les migrations Alembic
    if settings.sentry_dsn:
        try:
            import sentry_sdk

            sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.environment, traces_sample_rate=0.05)
        except ImportError:
            log.warning("sentry-sdk absent : suivi des erreurs désactivé")
    yield


app = FastAPI(title=f"{settings.app_name} API", version="2.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.globals.update(settings=settings, COUNTRIES=COUNTRIES, REGIONS=REGIONS, PLANS=billing.PLANS,
                             SECTOR_CODES=list(SECTORS), sector_label=sector_label, price_for=billing.price_for)


def detect_lang(request: Request, user: User | None = None) -> str:
    if user and user.company and user.company.language in LANGS:
        return user.company.language
    chosen = request.query_params.get("lang") or request.cookies.get("lang")
    if chosen in LANGS:
        return chosen
    return "en" if (request.headers.get("accept-language", "fr")[:2].lower() == "en") else "fr"


def page(request: Request, name: str, user: User | None = None, **ctx) -> HTMLResponse:
    lang = detect_lang(request, user)
    response = templates.TemplateResponse(request, name, {"user": user, "lang": lang, "t": translator(lang), **ctx})
    if request.query_params.get("lang") in LANGS:
        response.set_cookie("lang", request.query_params["lang"], max_age=365 * 86400)
    return response


def money(amount: float | None, currency: str) -> str:
    if not amount:
        return ""
    label = "FCFA" if currency in ("XOF", "XAF") else currency
    return f"{amount:,.0f} {label}".replace(",", " ")


templates.env.globals["money"] = money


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


def _signup(db: Session, data: SignupIn) -> User:
    if data.country not in COUNTRIES:
        raise HTTPException(400, "Pays inconnu / unknown country")
    if len(data.password) < 8:
        raise HTTPException(400, "Mot de passe : 8 caractères minimum / password: 8 characters minimum")
    if db.scalar(select(User).where(User.email == data.email.lower())):
        raise HTTPException(409, "Un compte existe déjà avec cet e-mail / account already exists")
    lang = data.language if data.language in LANGS else ("en" if COUNTRIES[data.country].lang == "en" else "fr")
    company = Company(
        name=data.company_name, country=data.country, currency=COUNTRIES[data.country].currency, language=lang,
        sectors=[s for s in data.sectors if s in CATEGORIES], keywords=data.keywords,
        target_countries=[c for c in data.target_countries if c in COUNTRIES] or [data.country],
        notify_email=data.email.lower(),
    )
    db.add(company)
    db.add(billing.start_trial(company))
    first_user = db.scalar(select(func.count(User.id))) == 0
    user = User(email=data.email.lower(), password_hash=hash_password(data.password), full_name=data.full_name,
                company=company, is_admin=first_user or data.email.lower() == settings.admin_email.lower())
    db.add(user)
    db.commit()
    return user


@app.post("/api/auth/signup")
def api_signup(data: SignupIn, db: Session = Depends(get_db)):
    user = _signup(db, data)
    return {"token": create_token(user), "company_id": user.company_id}


class LoginIn(BaseModel):
    email: EmailStr
    password: str


@app.post("/api/auth/login")
def api_login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Identifiants incorrects")
    return {"token": create_token(user)}


# ------------------------------------------------------------ Profil PME ---

PROFILE_FIELDS = ("id", "name", "country", "currency", "language", "sectors", "keywords", "excluded_keywords",
                  "target_countries", "min_amount", "max_amount", "notify_email", "notify_whatsapp",
                  "notify_telegram_chat")


class ProfileIn(BaseModel):
    sectors: list[str] | None = None
    keywords: list[str] | None = None
    excluded_keywords: list[str] | None = None
    target_countries: list[str] | None = None
    min_amount: float | None = None
    max_amount: float | None = None
    language: str | None = None
    notify_email: str | None = None
    notify_whatsapp: str | None = None
    notify_telegram_chat: str | None = None


def _check_plan_limits(company: Company, countries: list[str]) -> None:
    plan = billing.PLANS.get(company.subscription.plan if company.subscription else "essentiel")
    if plan and plan.max_countries and len(countries) > plan.max_countries:
        raise HTTPException(402, f"Formule {plan.name} : {plan.max_countries} pays au maximum / max countries")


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
    for k, v in patch.items():
        setattr(c, k, v)
    db.commit()
    return {"ok": True}


# -------------------------------------------------------- Appels d'offres ---

def _tender_dict(t: Tender, lang: str, m: Match | None = None) -> dict:
    d = {k: getattr(t, k) for k in ("id", "title", "reference", "buyer", "country", "zone", "url", "published_at",
                                    "deadline", "amount", "currency", "categories", "analysis_engine")}
    d |= {"summary": t.summary_for(lang), "checklist": t.checklist_for(lang)}
    if m:
        d |= {"score": m.score, "reasons": m.reasons, "status": m.status, "match_id": m.id}
    return d


@app.get("/api/matches")
def api_matches(status: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Match).where(Match.company_id == user.company_id).order_by(Match.id.desc()).limit(200)
    if status:
        q = q.where(Match.status == status)
    return [_tender_dict(m.tender, user.company.language, m) for m in db.scalars(q)]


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
    return _tender_dict(t, user.company.language, m)


# ------------------------------------------------------------ Facturation ---

@app.get("/api/plans")
def api_plans(country: str = "CI"):
    out = []
    for p in billing.PLANS.values():
        amount, cur = billing.price_for(p, country if country in COUNTRIES else "CI")
        out.append({"code": p.code, "name": p.name, "amount": amount, "currency": cur, "features": p.features,
                    "features_en": p.features_en, "max_countries": p.max_countries})
    return out


async def _checkout(user: User, plan: str, db: Session) -> tuple[Payment, str]:
    if plan not in billing.PLANS:
        raise HTTPException(400, "Formule inconnue / unknown plan")
    payment, url = await billing.create_checkout(user.company, plan, user.email)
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
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    if not billing.verify_stripe_signature(body, request.headers.get("stripe-signature", "")):
        raise HTTPException(401, "Signature invalide")
    event = await request.json()
    obj = (event.get("data") or {}).get("object") or {}
    if event.get("type") == "checkout.session.completed" and obj.get("payment_status") == "paid":
        _settle(db, _payment(db, obj.get("client_reference_id", "")), True)
    return {"ok": True}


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
        return current_user(db=db, authorization=None, sika_session=request.cookies.get("sika_session"))
    except HTTPException:
        return None


def _login_response(user: User) -> RedirectResponse:
    r = RedirectResponse("/app", status_code=303)
    r.set_cookie("sika_session", create_token(user), httponly=True, samesite="lax", max_age=7 * 86400,
                 secure=settings.base_url.startswith("https"))
    return r


@app.get("/", response_class=HTMLResponse)
def web_home(request: Request, db: Session = Depends(get_db)):
    return page(request, "landing.html", _web_user(request, db))


@app.get("/inscription", response_class=HTMLResponse)
@app.get("/signup", response_class=HTMLResponse)
def web_signup_form(request: Request):
    return page(request, "signup.html", error=None)


@app.post("/inscription")
@app.post("/signup")
def web_signup(request: Request, company_name: str = Form(...), country: str = Form(...), email: str = Form(...),
               password: str = Form(...), full_name: str = Form(""), language: str = Form(""),
               sectors: list[str] = Form([]), keywords: str = Form(""), db: Session = Depends(get_db)):
    try:
        user = _signup(db, SignupIn(company_name=company_name, country=country, email=email, password=password,
                                    full_name=full_name, language=language or detect_lang(request),
                                    sectors=sectors, keywords=_list(keywords)))
    except HTTPException as exc:
        return page(request, "signup.html", error=exc.detail)
    except ValueError:
        return page(request, "signup.html", error="E-mail invalide / invalid e-mail")
    return _login_response(user)


@app.get("/connexion", response_class=HTMLResponse)
@app.get("/login", response_class=HTMLResponse)
def web_login_form(request: Request):
    return page(request, "login.html", error=None)


@app.post("/connexion")
@app.post("/login")
def web_login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == email.lower().strip()))
    if not user or not verify_password(password, user.password_hash):
        return page(request, "login.html", error=translator(detect_lang(request))("bad_login"))
    return _login_response(user)


@app.get("/deconnexion")
def web_logout():
    r = RedirectResponse("/", status_code=303)
    r.delete_cookie("sika_session")
    return r


@app.get("/app", response_class=HTMLResponse)
def web_dashboard(request: Request, db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    matches = list(db.scalars(select(Match).where(Match.company_id == user.company_id, Match.status != "dismissed")
                              .order_by(Match.id.desc()).limit(100)))
    return page(request, "dashboard.html", user, company=user.company, matches=matches,
                active=billing.is_active(user.company))


@app.get("/app/ao/{tender_id}", response_class=HTMLResponse)
def web_tender(tender_id: int, request: Request, db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    m = db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    tender = db.get(Tender, tender_id)
    if not tender or (not m and not user.is_admin):
        raise HTTPException(404)
    return page(request, "tender.html", user, tender=tender, match=m)


@app.post("/app/ao/{tender_id}/statut")
def web_tender_status(tender_id: int, request: Request, status: str = Form(...), db: Session = Depends(get_db)):
    user = _web_user(request, db)
    m = user and db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    if m and status in ("new", "saved", "applied", "dismissed"):
        m.status = status
        db.commit()
    return RedirectResponse("/app" if status == "dismissed" else f"/app/ao/{tender_id}", status_code=303)


@app.get("/app/profil", response_class=HTMLResponse)
def web_profile_form(request: Request, db: Session = Depends(get_db), saved: bool = False, error: str = ""):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    regions = {COUNTRIES[c].region for c in user.company.target_countries if c in COUNTRIES}
    return page(request, "profile.html", user, company=user.company, saved=saved, error=error, open_regions=regions)


@app.post("/app/profil")
def web_profile(request: Request, sectors: list[str] = Form([]), target_countries: list[str] = Form([]),
                keywords: str = Form(""), excluded_keywords: str = Form(""), min_amount: str = Form(""),
                max_amount: str = Form(""), language: str = Form("fr"), notify_email: str = Form(""),
                notify_whatsapp: str = Form(""), notify_telegram_chat: str = Form(""), db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    c = db.get(Company, user.company_id)
    countries = [x for x in target_countries if x in COUNTRIES]
    try:
        _check_plan_limits(c, countries)
    except HTTPException as exc:
        return RedirectResponse(f"/app/profil?error={exc.detail}", status_code=303)
    c.sectors = [s for s in sectors if s in CATEGORIES]
    c.target_countries = countries
    c.keywords, c.excluded_keywords = _list(keywords), _list(excluded_keywords)
    c.min_amount = float(min_amount.replace(" ", "")) if min_amount.strip() else None
    c.max_amount = float(max_amount.replace(" ", "")) if max_amount.strip() else None
    c.language = language if language in LANGS else c.language
    c.notify_email, c.notify_whatsapp, c.notify_telegram_chat = notify_email, notify_whatsapp, notify_telegram_chat
    db.commit()
    return RedirectResponse("/app/profil?saved=1", status_code=303)


@app.get("/app/abonnement", response_class=HTMLResponse)
def web_billing(request: Request, db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    payments = list(db.scalars(select(Payment).where(Payment.company_id == user.company_id).order_by(Payment.id.desc())))
    return page(request, "billing.html", user, company=user.company, sub=user.company.subscription,
                payments=payments, active=billing.is_active(user.company))


@app.post("/app/abonnement")
async def web_checkout(request: Request, plan: str = Form(...), db: Session = Depends(get_db)):
    user = _web_user(request, db)
    if not user or plan not in billing.PLANS:
        return RedirectResponse("/connexion", status_code=303)
    _, url = await _checkout(user, plan, db)
    return RedirectResponse(url, status_code=303)
