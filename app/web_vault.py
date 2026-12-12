"""Pages et API du coffre-fort des pièces administratives."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from . import vault
from .auth import current_user
from .db import get_db
from .models import CompanyDocument, User
from .security import audit, csrf_protect, rate_limit

router = APIRouter(include_in_schema=False)
api = APIRouter()
CSRF = [Depends(csrf_protect)]


def _user(request: Request, db: Session) -> User:
    from .main import _web_user

    user = _web_user(request, db)
    if not user:
        raise HTTPException(303, headers={"Location": "/connexion"})
    return user


def _date(value: str) -> datetime | None:
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").replace(tzinfo=UTC) if value.strip() else None
    except ValueError:
        return None


@router.get("/app/coffre", response_class=HTMLResponse)
def vault_page(request: Request, db: Session = Depends(get_db)):
    from .main import page

    user = _user(request, db)
    docs = vault.documents(db, user.company_id)
    lang = user.company.language
    rows = [(d, vault.doc_state(d)) for d in docs]
    missing = [k for k in vault.DOC_KINDS if k != "autre" and not any(d.kind == k for d in docs)]
    return page(request, "vault.html", user, rows=rows, kinds=vault.DOC_KINDS, kind_label=vault.kind_label,
                missing=missing[:8], error=request.query_params.get("error", ""), saved=request.query_params.get("ok"),
                lang_docs=lang, max_mb=vault.MAX_FILE // (1024 * 1024))


@router.post("/app/coffre", dependencies=CSRF)
async def vault_upload(request: Request, kind: str = Form(...), issued_at: str = Form(""), expires_at: str = Form(""),
                       title: str = Form(""), file: UploadFile = File(...), db: Session = Depends(get_db)):
    user = _user(request, db)
    rate_limit(request, f"vault:{user.company_id}", 60, 3600)
    data = await file.read(vault.MAX_FILE + 1)
    try:
        doc = vault.add_document(db, user.company, kind, file.filename or "", data, _date(issued_at), _date(expires_at),
                                 title, user.id)
    except ValueError as exc:
        return RedirectResponse(f"/app/coffre?error={exc}", status_code=303)
    audit(db, "vault_upload", request, user, doc.kind, size=doc.size)
    return RedirectResponse("/app/coffre?ok=1", status_code=303)


def _doc(db: Session, user: User, doc_id: int) -> CompanyDocument:
    doc = db.get(CompanyDocument, doc_id)
    if doc is None or doc.company_id != user.company_id:  # cloisonnement strict entre entreprises
        raise HTTPException(404)
    return doc


@router.get("/app/coffre/{doc_id}/fichier")
def vault_download(doc_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    doc = _doc(db, user, doc_id)
    audit(db, "vault_download", request, user, doc.kind)
    return Response(vault.read_document(doc), media_type=doc.mime, headers={
        "Content-Disposition": f'attachment; filename="{doc.filename}"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store", "Content-Security-Policy": "default-src 'none'"})


@router.post("/app/coffre/{doc_id}/supprimer", dependencies=CSRF)
def vault_delete(doc_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    doc = _doc(db, user, doc_id)
    db.delete(doc)
    db.commit()
    audit(db, "vault_delete", request, user, doc.kind)
    return RedirectResponse("/app/coffre?ok=1", status_code=303)


@api.get("/api/vault")
def api_vault(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": d.id, "kind": d.kind, "label": vault.kind_label(d.kind, user.company.language), "title": d.title,
             "expires_at": d.expires_at, "state": vault.doc_state(d), "size": d.size}
            for d in vault.documents(db, user.company_id)]
