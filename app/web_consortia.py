"""Pages de l'espace de groupement et réponse aux demandes de mise en relation."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import consortia
from .db import get_db
from .models import Company, Consortium, ConsortiumMember, ConsortiumMessage, ConsortiumTask, Match, PartnerRequest, User
from .security import audit, csrf_protect, rate_limit

router = APIRouter(include_in_schema=False)
CSRF = [Depends(csrf_protect)]


def _user(request: Request, db: Session) -> User:
    from .main import _web_user

    user = _web_user(request, db)
    if not user:
        raise HTTPException(303, headers={"Location": "/connexion"})
    return user


def _consortium(db: Session, user: User, cid: int) -> tuple[Consortium, ConsortiumMember]:
    c = db.get(Consortium, cid)
    me = consortia.membership(db, cid, user.company_id) if c else None
    if c is None or me is None:  # seuls les membres voient le groupement
        raise HTTPException(404)
    return c, me


def _back(cid: int, anchor: str = "") -> RedirectResponse:
    return RedirectResponse(f"/app/groupements/{cid}{anchor}", status_code=303)


@router.post("/app/partenaires/{req_id}", dependencies=CSRF)
def answer_request(req_id: int, request: Request, action: str = Form(...), db: Session = Depends(get_db)):
    from .notify import send_email

    user = _user(request, db)
    req = db.get(PartnerRequest, req_id)
    if req is None or req.to_company_id != user.company_id or req.status != "sent" or action not in ("accept", "decline"):
        raise HTTPException(404)
    if action == "decline":
        req.status = "declined"
        db.commit()
        audit(db, "partner_declined", request, user, str(req.id))
        return RedirectResponse("/app/partenaires", status_code=303)
    c = consortia.accept_request(db, req)
    audit(db, "partner_accepted", request, user, str(req.id))
    try:
        send_email(req.from_company.notify_email, f"{user.company.name} accepte votre proposition de groupement",
                   f"<p><strong>{user.company.name}</strong> a accepté votre demande.</p>"
                   + (f"<p>Votre espace de groupement est prêt : /app/groupements/{c.id}</p>" if c else ""))
    except Exception:  # noqa: BLE001
        pass
    return RedirectResponse(f"/app/groupements/{c.id}" if c else "/app/partenaires", status_code=303)


@router.post("/app/ao/{tender_id}/groupement", dependencies=CSRF)
def start_consortium(tender_id: int, request: Request, db: Session = Depends(get_db)):
    from .main import checklist_for_company

    user = _user(request, db)
    m = db.scalar(select(Match).where(Match.company_id == user.company_id, Match.tender_id == tender_id))
    if m is None:
        raise HTTPException(404)
    c = consortia.create(db, user.company, m.tender, checklist_for_company(m.tender, user.company))
    audit(db, "consortium_create", request, user, str(c.id))
    return _back(c.id)


@router.get("/app/groupements", response_class=HTMLResponse)
def list_consortia(request: Request, db: Session = Depends(get_db)):
    from .main import page

    user = _user(request, db)
    rows = [(c, consortia.progress(db, c)) for c in consortia.for_company(db, user.company_id)]
    return page(request, "consortia.html", user, rows=rows)


def _known_partners(db: Session, user: User, c: Consortium) -> list[Company]:
    """Entreprises avec qui une mise en relation a été acceptée, pas encore membres."""
    reqs = db.scalars(select(PartnerRequest).where(PartnerRequest.status == "accepted", or_(
        PartnerRequest.from_company_id == user.company_id, PartnerRequest.to_company_id == user.company_id))).all()
    ids = {r.to_company_id if r.from_company_id == user.company_id else r.from_company_id for r in reqs}
    ids -= {m.company_id for m in c.members}
    return [db.get(Company, i) for i in sorted(ids)]


@router.get("/app/groupements/{cid}", response_class=HTMLResponse)
def show_consortium(cid: int, request: Request, db: Session = Depends(get_db)):
    from .main import page

    user = _user(request, db)
    c, me = _consortium(db, user, cid)
    tasks = db.scalars(select(ConsortiumTask).where(ConsortiumTask.consortium_id == cid).order_by(ConsortiumTask.id)).all()
    messages = db.scalars(select(ConsortiumMessage).where(ConsortiumMessage.consortium_id == cid)
                          .order_by(ConsortiumMessage.id.desc()).limit(100)).all()
    done, total = consortia.progress(db, c)
    shares = sum(m.share_pct or 0 for m in c.members)
    return page(request, "consortium.html", user, c=c, me=me, tasks=tasks, messages=list(reversed(messages)),
                done=done, total=total, is_lead=me.role == "chef_de_file", shares=shares,
                candidates=_known_partners(db, user, c) if me.role == "chef_de_file" else [])


@router.post("/app/groupements/{cid}/taches/{task_id}", dependencies=CSRF)
def update_task(cid: int, task_id: int, request: Request, status: str = Form(""), assignee: str = Form(""),
                db: Session = Depends(get_db)):
    user = _user(request, db)
    c, me = _consortium(db, user, cid)
    task = db.get(ConsortiumTask, task_id)
    if task is None or task.consortium_id != cid:
        raise HTTPException(404)
    is_lead = me.role == "chef_de_file"
    if status in consortia.TASK_STATUSES and (is_lead or task.assignee_company_id == user.company_id):
        task.status = status
    if assignee and is_lead:
        aid = int(assignee) if assignee.isdigit() else None
        if aid in {m.company_id for m in c.members}:
            task.assignee_company_id = aid
    consortia.touch(task)
    db.commit()
    return _back(cid, "#pieces")


@router.post("/app/groupements/{cid}/taches", dependencies=CSRF)
def add_task(cid: int, request: Request, title: str = Form(...), db: Session = Depends(get_db)):
    user = _user(request, db)
    c, me = _consortium(db, user, cid)
    if me.role != "chef_de_file" or not title.strip():
        raise HTTPException(403)
    db.add(ConsortiumTask(consortium_id=cid, title=title.strip()[:500], assignee_company_id=user.company_id))
    db.commit()
    return _back(cid, "#pieces")


@router.post("/app/groupements/{cid}/messages", dependencies=CSRF)
def post_message(cid: int, request: Request, text: str = Form(...), db: Session = Depends(get_db)):
    user = _user(request, db)
    _consortium(db, user, cid)
    rate_limit(request, f"consortium-msg:{user.id}", 60, 600)
    if text.strip():
        db.add(ConsortiumMessage(consortium_id=cid, company_id=user.company_id, user_id=user.id, text=text.strip()[:4000]))
        db.commit()
    return _back(cid, "#echanges")


@router.post("/app/groupements/{cid}/membres", dependencies=CSRF)
def manage_members(cid: int, request: Request, company_id: str = Form(""), member_id: str = Form(""), role: str = Form(""),
                   share_pct: str = Form(""), remove: str = Form(""), db: Session = Depends(get_db)):
    from .main import _num

    user = _user(request, db)
    c, me = _consortium(db, user, cid)
    if me.role != "chef_de_file":
        raise HTTPException(403)
    if company_id.isdigit():  # invitation d'un partenaire connu
        target = db.get(Company, int(company_id))
        if target is None or target not in _known_partners(db, user, c):
            raise HTTPException(404)
        try:
            consortia.add_member(db, c, target)
        except ValueError:
            pass
        audit(db, "consortium_add_member", request, user, str(cid), company=target.id)
        return _back(cid)
    member = db.get(ConsortiumMember, int(member_id)) if member_id.isdigit() else None
    if member is None or member.consortium_id != cid:
        raise HTTPException(404)
    if remove and member.role != "chef_de_file":
        db.delete(member)
    else:
        if role in ("membre", "sous_traitant") and member.role != "chef_de_file":
            member.role = role
        share = _num(share_pct)
        others = sum(m.share_pct or 0 for m in c.members if m.id != member.id)
        if share is not None and 0 <= share <= 100 - others:
            member.share_pct = share
    db.commit()
    return _back(cid)


@router.post("/app/groupements/{cid}/statut", dependencies=CSRF)
def consortium_status(cid: int, request: Request, status: str = Form(...), db: Session = Depends(get_db)):
    user = _user(request, db)
    c, me = _consortium(db, user, cid)
    if me.role != "chef_de_file" or status not in ("preparation", "depose", "abandonne"):
        raise HTTPException(403)
    c.status = status
    if status == "depose":
        for m in c.members:
            match = db.scalar(select(Match).where(Match.company_id == m.company_id, Match.tender_id == c.tender_id))
            if match:
                match.status = "applied"
    db.commit()
    audit(db, "consortium_status", request, user, str(cid), status=status)
    return _back(cid)
