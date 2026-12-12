"""Caution de soumission : demandes de cotation (entreprise), réponse des partenaires (lien sécurisé), console."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import bonds
from .countries import COUNTRIES
from .db import get_db
from .models import BondProvider, BondRequest, Match, User
from .security import audit, csrf_protect, rate_limit

router = APIRouter(include_in_schema=False)
CSRF = [Depends(csrf_protect)]


def _user(request: Request, db: Session) -> User:
    from .main import _web_user

    user = _web_user(request, db)
    if not user:
        raise HTTPException(303, headers={"Location": "/connexion"})
    return user


def bond_context(db: Session, company, tender, requirements: dict) -> dict:
    need = bonds.need_for(tender, requirements, company)
    providers = bonds.providers_for(db, company, tender.country, need.amount, need.currency) if need.amount else []
    offers = [(p, bonds.estimate_fee(p, need.amount, need.currency, need.validity_days)) for p in providers[:4]]
    existing = db.scalars(select(BondRequest).where(BondRequest.company_id == company.id,
                                                    BondRequest.tender_id == tender.id)).all()
    return {"need": need, "offers": offers, "requests": existing}


@router.post("/app/ao/{tender_id}/caution", dependencies=CSRF)
def request_bond(tender_id: int, request: Request, provider_id: int = Form(...), amount: str = Form(...),
                 currency: str = Form(...), validity_days: int = Form(120), message: str = Form(""),
                 db: Session = Depends(get_db)):
    from .main import _num
    from .notify import send_bond_request

    user = _user(request, db)
    rate_limit(request, f"bond:{user.company_id}", 20, 86400)
    m = db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    provider = db.get(BondProvider, provider_id)
    value = _num(amount)
    if m is None or provider is None or not provider.active or not value or not 7 <= validity_days <= 730 \
            or provider.brand_id not in (None, user.company.brand_id):
        raise HTTPException(404)
    req, token = bonds.create_request(db, user.company, m.tender, provider, value, currency.upper()[:3], validity_days, message)
    try:
        send_bond_request(req, token)
    except Exception:  # noqa: BLE001 - la demande reste visible dans la console
        pass
    audit(db, "bond_request", request, user, str(req.id), provider=provider.name, amount=value)
    return RedirectResponse("/app/cautions?ok=1", status_code=303)


@router.get("/app/cautions", response_class=HTMLResponse)
def my_bonds(request: Request, db: Session = Depends(get_db)):
    from .main import page

    user = _user(request, db)
    rows = db.scalars(select(BondRequest).where(BondRequest.company_id == user.company_id)
                      .order_by(BondRequest.id.desc()).limit(200)).all()
    return page(request, "bonds.html", user, rows=rows, saved=request.query_params.get("ok"))


@router.post("/app/cautions/{req_id}", dependencies=CSRF)
def my_bond_action(req_id: int, request: Request, action: str = Form(...), db: Session = Depends(get_db)):
    user = _user(request, db)
    req = db.get(BondRequest, req_id)
    if req is None or req.company_id != user.company_id:
        raise HTTPException(404)
    try:
        if action == "accept":
            bonds.accept(db, req)
        elif action == "cancel" and req.status in ("envoyee", "cotee", "acceptee"):
            req.status = "annulee"
            db.commit()
        else:
            raise ValueError
    except ValueError:
        return RedirectResponse("/app/cautions", status_code=303)
    audit(db, f"bond_{action}", request, user, str(req.id))
    return RedirectResponse("/app/cautions?ok=1", status_code=303)


# --------------------------------------------------------------- réponse du partenaire (sans compte) ---
@router.get("/caution/{token}", response_class=HTMLResponse)
def provider_page(token: str, request: Request, db: Session = Depends(get_db)):
    from .main import page

    rate_limit(request, "bond-link", 60, 600)
    req = bonds.by_token(db, token)
    if req is None:
        raise HTTPException(404)
    return page(request, "bond_provider.html", None, req=req, token=token, done=request.query_params.get("ok"),
                noindex=True)


@router.post("/caution/{token}", dependencies=CSRF)
def provider_answer(token: str, request: Request, action: str = Form(...), fee: str = Form(""), conditions: str = Form(""),
                    db: Session = Depends(get_db)):
    from .main import _num
    from .notify import send_bond_update

    rate_limit(request, "bond-link-post", 30, 600)
    req = bonds.by_token(db, token)
    if req is None:
        raise HTTPException(404)
    try:
        bonds.provider_reply(db, req, action, _num(fee) if action == "quote" else None, conditions)
    except ValueError:
        return RedirectResponse(f"/caution/{token}", status_code=303)
    audit(db, f"bond_provider_{action}", request, None, str(req.id), provider=req.provider.name)
    try:
        send_bond_update(req)
    except Exception:  # noqa: BLE001
        pass
    return RedirectResponse(f"/caution/{token}?ok=1", status_code=303)


# ------------------------------------------------------------------------------ console ---
def _admin(request: Request, db: Session = Depends(get_db)) -> User:
    from .admin import admin_web

    return admin_web(request, db)


@router.get("/admin/cautions", response_class=HTMLResponse)
def admin_bonds(request: Request, user: User = Depends(_admin), db: Session = Depends(get_db)):
    from .admin import _page
    from .models import Brand

    providers = db.scalars(select(BondProvider).order_by(BondProvider.active.desc(), BondProvider.name)).all()
    reqs = db.scalars(select(BondRequest).order_by(BondRequest.id.desc()).limit(200)).all()
    commission = db.execute(select(BondRequest.currency, func.sum(BondRequest.commission_amount))
                            .where(BondRequest.status.in_(("acceptee", "emise"))).group_by(BondRequest.currency)).all()
    return _page(request, "admin_bonds.html", user, providers=providers, reqs=reqs, commission=commission,
                 countries=COUNTRIES, brands=db.scalars(select(Brand)).all())


@router.post("/admin/cautions/partenaires", dependencies=CSRF)
def admin_add_provider(request: Request, name: str = Form(...), kind: str = Form("banque"), contact_email: str = Form(...),
                       contact_phone: str = Form(""), countries: list[str] = Form([]), fee_pct: str = Form("1"),
                       min_fee_usd: str = Form("0"), min_amount_usd: str = Form(""), max_amount_usd: str = Form(""),
                       processing_days: str = Form("3"), commission_pct: str = Form("0"), brand_id: str = Form(""),
                       user: User = Depends(_admin), db: Session = Depends(get_db)):
    from .main import _intval, _num

    if "@" not in contact_email or kind not in ("banque", "assurance", "microfinance", "garant"):
        return RedirectResponse("/admin/cautions?erreur=1", status_code=303)
    p = BondProvider(name=name.strip()[:200], kind=kind, contact_email=contact_email.strip()[:200],
                     contact_phone=contact_phone.strip()[:40], countries=[c for c in countries if c in COUNTRIES],
                     fee_pct=min(_num(fee_pct) or 0, 20), min_fee_usd=_num(min_fee_usd) or 0,
                     min_amount_usd=_num(min_amount_usd), max_amount_usd=_num(max_amount_usd),
                     processing_days=_intval(processing_days) or 3, commission_pct=min(_num(commission_pct) or 0, 100),
                     brand_id=_intval(brand_id))
    db.add(p)
    db.commit()
    audit(db, "bond_provider_add", request, user, p.name)
    return RedirectResponse("/admin/cautions?ok=1", status_code=303)


@router.post("/admin/cautions/partenaires/{provider_id}", dependencies=CSRF)
def admin_toggle_provider(provider_id: int, request: Request, user: User = Depends(_admin), db: Session = Depends(get_db)):
    p = db.get(BondProvider, provider_id)
    if p is None:
        raise HTTPException(404)
    p.active = not p.active
    db.commit()
    audit(db, "bond_provider_toggle", request, user, p.name, active=p.active)
    return RedirectResponse("/admin/cautions", status_code=303)
