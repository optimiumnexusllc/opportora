"""Décision « on y va ou pas » : dépôt du dossier d'appel d'offres et verdict (web et API)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import gonogo, vault
from .auth import current_user
from .db import get_db
from .models import Company, Match, Tender, TenderDossier, User
from .security import audit, csrf_protect, rate_limit

router = APIRouter(include_in_schema=False)
api = APIRouter()
CSRF = [Depends(csrf_protect)]


def verdict_for(db: Session, company: Company, tender: Tender, with_vault: bool = True) -> tuple[gonogo.Verdict, TenderDossier | None]:
    from .main import checklist_for_company

    dossier = db.scalar(select(TenderDossier).where(TenderDossier.company_id == company.id,
                                                    TenderDossier.tender_id == tender.id))
    req = dict(gonogo.tender_requirements(tender))
    if dossier:
        req.update({k: v for k, v in dossier.requirements.items() if v is not None})
    statuses = None
    if with_vault:
        statuses = vault.checklist_status(vault.documents(db, company.id), checklist_for_company(tender, company), tender.deadline)
    v = gonogo.evaluate(company, tender, req, statuses, gonogo.days_until(tender.deadline))
    v.from_dossier, v.engine = dossier is not None, dossier.engine if dossier else "rules"
    return v, dossier


def _match(db: Session, user: User, tender_id: int) -> tuple[Match, Tender]:
    m = db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    if m is None:
        raise HTTPException(404)
    return m, m.tender


@router.post("/app/ao/{tender_id}/dossier", dependencies=CSRF)
async def upload_dossier(tender_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db)):
    from .main import _web_user

    user = _web_user(request, db)
    if not user:
        return RedirectResponse("/connexion", status_code=303)
    rate_limit(request, f"dossier:{user.company_id}", 20, 3600)
    _m, tender = _match(db, user, tender_id)
    data = await file.read(gonogo.MAX_PDF + 1)
    try:
        text, pages, ocr = await run_in_threadpool(gonogo.read_pdf, data)  # l'OCR peut prendre du temps
    except Exception:  # noqa: BLE001 - PDF corrompu, chiffré ou trop lourd
        return RedirectResponse(f"/app/ao/{tender_id}?dossier=erreur#decision", status_code=303)
    requirements, engine = await gonogo.analyse_text(text)
    dossier = db.scalar(select(TenderDossier).where(TenderDossier.company_id == user.company_id,
                                                    TenderDossier.tender_id == tender_id))
    if dossier is None:
        dossier = TenderDossier(company_id=user.company_id, tender_id=tender_id)
        db.add(dossier)
    dossier.filename = (file.filename or "dossier.pdf")[:200]
    dossier.pages, dossier.ocr, dossier.text, dossier.requirements, dossier.engine = pages, ocr, text, requirements, engine
    db.commit()
    audit(db, "dossier_upload", request, user, str(tender_id), pages=pages, ocr=ocr, engine=engine)
    return RedirectResponse(f"/app/ao/{tender_id}#decision", status_code=303)


@api.get("/api/tenders/{tender_id}/decision")
def api_decision(tender_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _m, tender = _match(db, user, tender_id)
    v, _d = verdict_for(db, user.company, tender)
    lang = user.company.language
    db.commit()
    return {"decision": v.decision, "score": v.score, "from_dossier": v.from_dossier, "engine": v.engine,
            "criteria": [{"code": c.code, "status": c.status, "text": gonogo.criterion_text(c, lang)} for c in v.criteria],
            "risks": v.requirements.get("key_risks", [])}
