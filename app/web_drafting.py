"""Rédaction assistée : pages d'édition et export Word."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import drafting
from .db import get_db
from .models import Consortium, ConsortiumMember, Draft, Match, TenderDossier, User
from .security import audit, csrf_protect, rate_limit

router = APIRouter(include_in_schema=False)
CSRF = [Depends(csrf_protect)]


def _ctx(request: Request, db: Session, tender_id: int, kind: str):
    from .main import _web_user

    user = _web_user(request, db)
    if not user:
        raise HTTPException(303, headers={"Location": "/connexion"})
    if kind not in drafting.KINDS:
        raise HTTPException(404)
    m = db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    if m is None:
        raise HTTPException(404)
    draft = db.scalar(select(Draft).where(Draft.company_id == user.company_id, Draft.tender_id == tender_id,
                                          Draft.kind == kind))
    consortium = db.scalar(select(Consortium).join(ConsortiumMember).where(
        Consortium.tender_id == tender_id, ConsortiumMember.company_id == user.company_id))
    return user, m.tender, draft, consortium


@router.get("/app/ao/{tender_id}/redaction/{kind}", response_class=HTMLResponse)
def edit(tender_id: int, kind: str, request: Request, db: Session = Depends(get_db)):
    from . import gonogo
    from .main import page

    user, tender, draft, consortium = _ctx(request, db, tender_id, kind)
    fields = (draft.fields if draft else None) or drafting.defaults(user.company, tender, consortium,
                                                                    gonogo.tender_requirements(tender))
    body = draft.body if draft and draft.body else drafting.to_text(
        drafting.render(kind, user.company, tender, fields, "fr", consortium))
    from .engines.analyzers import resolve_mode

    return page(request, "drafting.html", user, tender=tender, kind=kind, kinds=drafting.KINDS, fields=fields, body=body,
                draft=draft, consortium=consortium, ai=resolve_mode() != "rules", saved=request.query_params.get("ok"),
                ai_error=request.query_params.get("ia") == "erreur")


@router.post("/app/ao/{tender_id}/redaction/{kind}", dependencies=CSRF)
async def save(tender_id: int, kind: str, request: Request, db: Session = Depends(get_db)):
    user, tender, draft, consortium = _ctx(request, db, tender_id, kind)
    form = await request.form()
    action = form.get("action", "save")
    fields = {k: str(form.get(k, "")).strip()[:300] for k in drafting.FIELDS}
    if draft is None:
        draft = Draft(company_id=user.company_id, tender_id=tender_id, kind=kind)
        db.add(draft)
    draft.fields = fields
    if action == "regenerate":  # les champs ont changé : le texte est recomposé
        draft.body, draft.engine = drafting.to_text(drafting.render(kind, user.company, tender, fields, "fr", consortium)), "modele"
    elif action == "ai" and kind == "offre_technique":
        rate_limit(request, f"draft-ai:{user.company_id}", 10, 3600)
        dossier = db.scalar(select(TenderDossier).where(TenderDossier.company_id == user.company_id,
                                                        TenderDossier.tender_id == tender_id))
        try:
            text = await drafting.enrich_technical(user.company, tender, dossier.text if dossier else "")
        except Exception:  # noqa: BLE001
            text = ""
        if not text:
            db.commit()
            return RedirectResponse(f"/app/ao/{tender_id}/redaction/{kind}?ia=erreur", status_code=303)
        head = drafting.to_text(drafting.render(kind, user.company, tender, fields, "fr", consortium)[:1])
        draft.body, draft.engine = f"{head}\n\n{text}", "ia"
    else:
        draft.body = str(form.get("body", ""))[:100_000]
    draft.updated_at = datetime.now(UTC)
    db.commit()
    audit(db, "draft_save", request, user, f"{tender_id}:{kind}", step=action)
    if action == "download":
        return RedirectResponse(f"/app/ao/{tender_id}/redaction/{kind}/word", status_code=303)
    return RedirectResponse(f"/app/ao/{tender_id}/redaction/{kind}?ok=1", status_code=303)


@router.get("/app/ao/{tender_id}/redaction/{kind}/word")
def download(tender_id: int, kind: str, request: Request, db: Session = Depends(get_db)):
    from .main import current_brand

    user, tender, draft, consortium = _ctx(request, db, tender_id, kind)
    body = draft.body if draft and draft.body else drafting.to_text(drafting.render(
        kind, user.company, tender, drafting.defaults(user.company, tender, consortium), "fr", consortium))
    data = drafting.to_docx(body, current_brand(request, user).name)
    filename = f"{kind.replace('_', '-')}-{tender_id}.docx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "private, no-store"})


def drafts_for(db: Session, user: User, tender_id: int) -> dict[str, Draft]:
    return {d.kind: d for d in db.scalars(select(Draft).where(Draft.company_id == user.company_id, Draft.tender_id == tender_id))}
