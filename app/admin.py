"""Console d'administration (/admin) : pilotage de la plateforme. Réservée aux administrateurs ;
double authentification obligatoire en production ; chaque action est tracée dans le journal d'audit."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import auth, billing
from .config import get_settings
from .countries import COUNTRIES
from .db import get_db
from .engines.base import load_sources
from .fx import to_usd
from .models import AuditLog, Brand, Company, Match, PartnerRequest, Payment, Run, Subscription, Tender, User
from .security import audit, csrf_protect

router = APIRouter(prefix="/admin", include_in_schema=False)
CSRF = [Depends(csrf_protect)]


def admin_web(request: Request, db: Session = Depends(get_db)) -> User:
    try:
        user = auth.current_user(request, db, None)
    except HTTPException:
        raise HTTPException(303, headers={"Location": "/connexion"}) from None
    if not user.is_admin:
        raise HTTPException(404)  # on ne révèle pas l'existence de la console
    s = get_settings()
    if s.admin_require_2fa and s.environment == "production" and not user.totp_enabled:
        raise HTTPException(303, headers={"Location": "/app/securite?error=admin2fa"})
    return user


def _get(db: Session, model, ident: int):
    obj = db.get(model, ident)
    if obj is None:
        raise HTTPException(404)
    return obj


def _page(request: Request, name: str, user: User, **ctx):
    from .main import page

    return page(request, name, user, section=name.removeprefix("admin_").removesuffix(".html"), **ctx)


@router.get("", response_class=HTMLResponse)
def overview(request: Request, user: User = Depends(admin_web), db: Session = Depends(get_db)):
    now = datetime.now(UTC)
    subs = db.execute(select(Subscription.plan, Subscription.status, func.count()).group_by(Subscription.plan, Subscription.status)).all()
    paid_30 = db.execute(select(Payment.amount, Payment.currency).where(Payment.status == "paid",
                                                                        Payment.created_at >= now - timedelta(days=30))).all()
    mrr_usd = sum(to_usd(a, c) or 0 for a, c in paid_30)
    kpis = {
        "companies": db.scalar(select(func.count(Company.id))),
        "foreign": db.scalar(select(func.count(Company.id)).where(Company.country.not_in(list(COUNTRIES)))),
        "brands": db.scalar(select(func.count(Brand.id))),
        "active_paid": db.scalar(select(func.count(Subscription.id)).where(Subscription.status == "active",
                                                                           Subscription.current_period_end > now)),
        "trials": db.scalar(select(func.count(Subscription.id)).where(Subscription.status == "trial",
                                                                      Subscription.current_period_end > now)),
        "revenue_30d_usd": round(mrr_usd),
        "tenders": db.scalar(select(func.count(Tender.id))),
        "tenders_24h": db.scalar(select(func.count(Tender.id)).where(Tender.collected_at >= now - timedelta(days=1))),
        "matches_24h": db.scalar(select(func.count(Match.id)).join(Tender).where(Tender.collected_at >= now - timedelta(days=1))),
        "partner_requests": db.scalar(select(func.count(PartnerRequest.id))),
        "suspended": db.scalar(select(func.count(Company.id)).where(Company.suspended.is_(True))),
        "sick_sources": len(__import__("app.health", fromlist=["sick"]).sick(db)),
    }
    runs = db.scalars(select(Run).order_by(Run.id.desc()).limit(7)).all()
    alerts = db.scalars(select(AuditLog).where(AuditLog.action.in_(["login_locked", "totp_failed", "login_suspended"]))
                        .order_by(AuditLog.id.desc()).limit(8)).all()
    return _page(request, "admin_overview.html", user, kpis=kpis, subs=subs, runs=runs, alerts=alerts)


@router.get("/entreprises", response_class=HTMLResponse)
def companies(request: Request, q: str = "", user: User = Depends(admin_web), db: Session = Depends(get_db)):
    query = select(Company).order_by(Company.id.desc()).limit(200)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(Company.name.ilike(like), Company.notify_email.ilike(like), Company.country == q.upper()))
    return _page(request, "admin_companies.html", user, companies=db.scalars(query).all(), q=q)


@router.get("/entreprises/{company_id}", response_class=HTMLResponse)
def company_detail(company_id: int, request: Request, user: User = Depends(admin_web), db: Session = Depends(get_db)):
    c = _get(db, Company, company_id)
    users = db.scalars(select(User).where(User.company_id == c.id)).all()
    payments = db.scalars(select(Payment).where(Payment.company_id == c.id).order_by(Payment.id.desc()).limit(20)).all()
    n_matches = db.scalar(select(func.count(Match.id)).where(Match.company_id == c.id))
    return _page(request, "admin_company.html", user, c=c, users=users, payments=payments, n_matches=n_matches,
                 msg=request.query_params.get("msg", ""))


@router.post("/entreprises/{company_id}/abonnement", dependencies=CSRF)
def company_plan(company_id: int, request: Request, plan: str = Form(...), days: int = Form(0),
                 user: User = Depends(admin_web), db: Session = Depends(get_db)):
    c = db.get(Company, company_id)
    if not c or plan not in billing.PLANS or not 0 <= days <= 400:
        raise HTTPException(400)
    sub = c.subscription or Subscription(company=c, plan=plan, status="active", current_period_end=datetime.now(UTC))
    old = (sub.plan, sub.status, str(sub.current_period_end))
    sub.plan = plan
    if days:
        end = sub.current_period_end.replace(tzinfo=sub.current_period_end.tzinfo or UTC)
        sub.current_period_end = max(end, datetime.now(UTC)) + timedelta(days=days)
        sub.status = "active"
    db.add(sub)
    db.commit()
    audit(db, "admin_subscription", request, user, target=f"company:{c.id}", old=old, plan=plan, days=days)
    return RedirectResponse(f"/admin/entreprises/{c.id}?msg=ok", status_code=303)


@router.post("/entreprises/{company_id}/suspension", dependencies=CSRF)
def company_suspend(company_id: int, request: Request, suspended: str = Form("0"), reason: str = Form(""),
                    user: User = Depends(admin_web), db: Session = Depends(get_db)):
    c = db.get(Company, company_id)
    if not c or c.id == user.company_id:
        raise HTTPException(400, "Impossible de suspendre sa propre entreprise")
    c.suspended = suspended == "1"
    if c.suspended:
        for u in db.scalars(select(User).where(User.company_id == c.id)):
            auth.revoke_all_sessions(db, u)
    db.commit()
    audit(db, "admin_suspend" if c.suspended else "admin_reactivate", request, user, target=f"company:{c.id}", reason=reason)
    return RedirectResponse(f"/admin/entreprises/{c.id}?msg=ok", status_code=303)


@router.post("/utilisateurs/{user_id}/securite", dependencies=CSRF)
def user_security(user_id: int, request: Request, action: str = Form(...), user: User = Depends(admin_web),
                  db: Session = Depends(get_db)):
    u = _get(db, User, user_id)
    if action == "reset_2fa":
        u.totp_enabled, u.totp_secret_enc = False, ""
    elif action != "revoke_sessions":
        raise HTTPException(400)
    auth.revoke_all_sessions(db, u)
    audit(db, f"admin_{action}", request, user, target=f"user:{u.id}")
    return RedirectResponse(f"/admin/entreprises/{u.company_id}?msg=ok", status_code=303)


@router.get("/appels-offres", response_class=HTMLResponse)
def tenders(request: Request, q: str = "", country: str = "", user: User = Depends(admin_web), db: Session = Depends(get_db)):
    query = select(Tender).order_by(Tender.id.desc()).limit(200)
    if q:
        query = query.where(Tender.title.ilike(f"%{q.strip()}%"))
    if country:
        query = query.where(Tender.country == country.upper())
    return _page(request, "admin_tenders.html", user, tenders=db.scalars(query).all(), q=q, country=country)


@router.get("/sources", response_class=HTMLResponse)
def sources(request: Request, user: User = Depends(admin_web), db: Session = Depends(get_db)):
    last = db.scalar(select(Run).where(Run.finished_at.is_not(None)).order_by(Run.id.desc()))
    errors = {e.split(":", 1)[0]: e for e in (last.errors if last else [])}
    counts = dict(db.execute(select(Tender.source_id, func.count(Tender.id)).group_by(Tender.source_id)).all())
    from . import health

    states = health.snapshot(db)
    srcs = load_sources(include_disabled=True)
    summary = {k: 0 for k in ("ok", "vide", "erreur", "jamais")}
    for src in srcs:
        if src.enabled and src.url:
            st = states.get(src.id)
            summary[st.status if st else "jamais"] += 1
    return _page(request, "admin_sources.html", user, sources=srcs, errors=errors, counts=counts, last=last,
                 states=states, summary=summary, ai=health.ai_status())


@router.post("/sources/{source_id}/reinitialiser", dependencies=CSRF)
def source_reset(source_id: str, request: Request, user: User = Depends(admin_web), db: Session = Depends(get_db)):
    """Après correction d'une source : remet ses compteurs à zéro et lui rend la lecture simple."""
    from .models import SourceHealth

    h = db.get(SourceHealth, source_id)
    if h:
        h.consecutive_failures = h.consecutive_empty = 0
        h.escalated, h.alerted_at, h.last_error = False, None, ""
        db.commit()
        audit(db, "source_reset", request, user, source_id)
    return RedirectResponse("/admin/sources", status_code=303)


@router.post("/veille", dependencies=CSRF)
def run_now(request: Request, background: BackgroundTasks, sources: str = Form(""), send: str = Form("0"),
            user: User = Depends(admin_web)):
    from .pipeline import run_daily

    ids = [s.strip() for s in sources.split(",") if s.strip()] or None
    background.add_task(run_daily, ids, send == "1")
    from .db import SessionLocal

    with SessionLocal() as db:
        audit(db, "admin_run", request, user, sources=",".join(ids or ["toutes"]), send=send == "1")
    return RedirectResponse("/admin/sources?started=1", status_code=303)


@router.get("/paiements", response_class=HTMLResponse)
def payments(request: Request, user: User = Depends(admin_web), db: Session = Depends(get_db)):
    rows = db.execute(select(Payment, Company.name).join(Company, Company.id == Payment.company_id)
                      .order_by(Payment.id.desc()).limit(300)).all()
    return _page(request, "admin_payments.html", user, rows=rows)


@router.get("/partenariats", response_class=HTMLResponse)
def partnerships(request: Request, user: User = Depends(admin_web), db: Session = Depends(get_db)):
    reqs = db.scalars(select(PartnerRequest).order_by(PartnerRequest.id.desc()).limit(300)).all()
    return _page(request, "admin_partners.html", user, reqs=reqs)


@router.get("/audit", response_class=HTMLResponse)
def audit_log(request: Request, action: str = "", user: User = Depends(admin_web), db: Session = Depends(get_db)):
    query = select(AuditLog).order_by(AuditLog.id.desc()).limit(500)
    if action:
        query = query.where(AuditLog.action == action)
    actions = [a for (a,) in db.execute(select(AuditLog.action).distinct()).all()]
    return _page(request, "admin_audit.html", user, logs=db.scalars(query).all(), action=action, actions=sorted(actions))
