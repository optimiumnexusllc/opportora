"""Base des résultats d'attribution : recherche, prix de référence, concurrents (web, console, API)."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from . import awards
from .auth import current_user
from .countries import COUNTRIES
from .db import SessionLocal, get_db
from .models import User
from .security import audit, csrf_protect

router = APIRouter(include_in_schema=False)
api = APIRouter()
CSRF = [Depends(csrf_protect)]


def _plan_allows(user: User) -> bool:
    from .main import _plan

    return _plan(user.company).code != "essentiel" or user.is_admin


@router.get("/app/attributions", response_class=HTMLResponse)
def awards_page(request: Request, q: str = "", pays: str = "", secteur: str = "", titulaire: str = "",
                db: Session = Depends(get_db)):
    from .main import _web_user, page

    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    if not _plan_allows(user):
        return page(request, "awards.html", user, locked=True, rows=[], stats=None, f={}, countries=COUNTRIES)
    rows = awards.search(db, q, pays, secteur, titulaire)
    return page(request, "awards.html", user, locked=False, rows=rows[:100], stats=awards.stats(rows),
                f={"q": q, "pays": pays, "secteur": secteur, "titulaire": titulaire}, countries=COUNTRIES,
                total=awards.total(db))


@api.get("/api/awards")
def api_awards(q: str = "", country: str = "", sector: str = "", supplier: str = "",
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not _plan_allows(user):
        raise HTTPException(402, "Formule Pro ou Entreprise / Pro or Enterprise plan")
    rows = awards.search(db, q, country, sector, supplier)
    return {"stats": awards.stats(rows),
            "awards": [{"title": a.title, "country": a.country, "buyer": a.buyer, "supplier": a.supplier,
                        "amount": a.amount, "currency": a.currency, "amount_usd": a.amount_usd,
                        "awarded_at": a.awarded_at, "source": a.source} for a in rows[:100]]}


def _admin(request: Request, db: Session = Depends(get_db)) -> User:
    from .admin import admin_web

    return admin_web(request, db)


@router.get("/admin/attributions", response_class=HTMLResponse)
def admin_awards(request: Request, user: User = Depends(_admin), db: Session = Depends(get_db)):
    from sqlalchemy import func, select

    from .admin import _page
    from .models import Award

    per_source = db.execute(select(Award.source, func.count(Award.id), func.max(Award.awarded_at))
                            .group_by(Award.source).order_by(func.count(Award.id).desc())).all()
    return _page(request, "admin_awards.html", user, per_source=per_source, total=awards.total(db), countries=COUNTRIES,
                 result=request.query_params)


@router.post("/admin/attributions/import", dependencies=CSRF)
async def admin_awards_import(request: Request, country: str = Form(...), source: str = Form("import"),
                              file: UploadFile = File(...), user: User = Depends(_admin), db: Session = Depends(get_db)):
    data = await file.read(25 * 1024 * 1024 + 1)
    try:
        rows = await run_in_threadpool(awards.read_table, file.filename or "", data, country.upper())
    except Exception:  # noqa: BLE001
        return RedirectResponse("/admin/attributions?erreur=1", status_code=303)
    added = awards.save(db, (source.strip() or "import")[:60], rows)
    audit(db, "awards_import", request, user, file.filename or "", added=added)
    return RedirectResponse(f"/admin/attributions?ajoutes={added}&lues={len(rows)}", status_code=303)


async def _collect_now() -> None:
    with SessionLocal() as db:
        await awards.collect(db)


@router.post("/admin/attributions/collecte", dependencies=CSRF)
def admin_awards_collect(request: Request, background: BackgroundTasks, user: User = Depends(_admin),
                         db: Session = Depends(get_db)):
    background.add_task(_collect_now)
    audit(db, "awards_collect", request, user)
    return RedirectResponse("/admin/attributions?collecte=1", status_code=303)
