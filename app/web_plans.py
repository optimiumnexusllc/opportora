"""Marchés prévus (plans de passation) : page client, import et liste dans la console."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import plans
from .auth import admin_user, current_user
from .countries import COUNTRIES
from .db import get_db
from .models import PlanMatch, PlannedProcurement, User
from .security import audit, csrf_protect

router = APIRouter(include_in_schema=False)
api = APIRouter()
CSRF = [Depends(csrf_protect)]


def _user(request: Request, db: Session) -> User:
    from .main import _web_user

    user = _web_user(request, db)
    if not user:
        raise HTTPException(303, headers={"Location": "/connexion"})
    return user


@router.get("/app/prevus", response_class=HTMLResponse)
def planned_page(request: Request, db: Session = Depends(get_db)):
    from .main import page

    user = _user(request, db)
    q = select(PlanMatch).join(PlannedProcurement).where(PlanMatch.company_id == user.company_id,
                                                          PlanMatch.status != "dismissed")
    rows = list(db.scalars(q.order_by(PlannedProcurement.planned_launch.is_(None), PlannedProcurement.planned_launch,
                                      PlanMatch.score.desc()).limit(300)))
    return page(request, "planned.html", user, rows=rows, now=datetime.now(UTC))


@router.post("/app/prevus/{match_id}", dependencies=CSRF)
def planned_status(match_id: int, request: Request, status: str = Form(...), db: Session = Depends(get_db)):
    user = _user(request, db)
    pm = db.get(PlanMatch, match_id)
    if pm is None or pm.company_id != user.company_id or status not in ("watched", "dismissed", "new"):
        raise HTTPException(404)
    pm.status = status
    db.commit()
    return RedirectResponse("/app/prevus", status_code=303)


# ------------------------------------------------------------------------------ console ---
def _admin(request: Request, db: Session = Depends(get_db)) -> User:
    from .admin import admin_web

    return admin_web(request, db)


@router.get("/admin/plans", response_class=HTMLResponse)
def admin_plans(request: Request, user: User = Depends(_admin), db: Session = Depends(get_db)):
    from .admin import _page

    sources = db.execute(select(PlannedProcurement.source, PlannedProcurement.country, func.count(PlannedProcurement.id),
                                func.max(PlannedProcurement.created_at))
                         .group_by(PlannedProcurement.source, PlannedProcurement.country)
                         .order_by(func.max(PlannedProcurement.created_at).desc()).limit(100)).all()
    latest = db.scalars(select(PlannedProcurement).order_by(PlannedProcurement.id.desc()).limit(50)).all()
    totals = {"plans": db.scalar(select(func.count(PlannedProcurement.id))) or 0,
              "published": db.scalar(select(func.count(PlannedProcurement.id)).where(PlannedProcurement.tender_id.is_not(None))) or 0,
              "matches": db.scalar(select(func.count(PlanMatch.id))) or 0}
    return _page(request, "admin_plans.html", user, sources=sources, latest=latest, totals=totals, countries=COUNTRIES,
                 result=request.query_params)


@router.post("/admin/plans", dependencies=CSRF)
async def admin_plans_import(request: Request, country: str = Form(...), buyer: str = Form(""), year: str = Form(""),
                             file: UploadFile = File(...), user: User = Depends(_admin), db: Session = Depends(get_db)):
    data = await file.read(25 * 1024 * 1024 + 1)
    name = file.filename or "plan"
    default_year = int(year) if year.isdigit() else datetime.now(UTC).year
    try:
        rows, engine = await run_in_threadpool(plans.read_file, name, data, default_year)
        if engine == "pdf" and len(rows) < 3:  # tableau PDF difficile : lecture par l'IA si disponible
            from .gonogo import read_pdf

            text, _p, _o = await run_in_threadpool(read_pdf, data)
            rows = await plans.rows_with_ai(text) or rows
    except Exception:  # noqa: BLE001 - fichier illisible
        return RedirectResponse("/admin/plans?erreur=fichier", status_code=303)
    added, skipped = plans.import_rows(db, rows, country.upper(), name, buyer.strip())
    matched = plans.match_plans(db)
    audit(db, "plans_import", request, user, name, added=added, skipped=skipped, matched=matched)
    return RedirectResponse(f"/admin/plans?ajoutes={added}&ignores={skipped}&rapproches={matched}", status_code=303)


class PlanIn(BaseModel):
    title: str
    country: str
    buyer: str = ""
    method: str = ""
    amount: float | None = None
    currency: str = ""
    launch: str | None = None


class PlansIn(BaseModel):
    source: str
    rows: list[PlanIn]


@api.post("/api/admin/plans")
def api_plans_import(data: PlansIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Import automatisé (agents de collecte, partenaires) : lignes de plans de passation au format JSON."""
    rows = [plans.PlanRow(title=r.title[:1000], buyer=r.buyer, method=r.method, amount=r.amount, currency=r.currency,
                          launch=plans.parse_date(r.launch), country=r.country.upper()) for r in data.rows[:plans.MAX_ROWS]]
    added, skipped = plans.import_rows(db, rows, "", data.source)
    return {"added": added, "skipped": skipped, "matched": plans.match_plans(db)}


@api.get("/api/plans/upcoming")
def api_upcoming(user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(PlanMatch).join(PlannedProcurement).where(PlanMatch.company_id == user.company_id,
                                                          PlanMatch.status != "dismissed")
    return [{"id": m.plan.id, "title": m.plan.title, "buyer": m.plan.buyer, "country": m.plan.country,
             "method": m.plan.method, "amount": m.plan.amount, "currency": m.plan.currency,
             "planned_launch": m.plan.planned_launch, "published_tender_id": m.plan.tender_id, "score": m.score}
            for m in db.scalars(q.limit(300))]
