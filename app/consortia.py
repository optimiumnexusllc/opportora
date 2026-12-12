"""Espace de groupement : former un groupement pour un appel d'offres, se répartir les pièces, échanger."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Company, Consortium, ConsortiumMember, ConsortiumTask, Match, PartnerRequest, Tender

ROLES = ("chef_de_file", "membre", "sous_traitant")
TASK_STATUSES = ("a_faire", "en_cours", "fait")
MAX_MEMBERS = 10


def membership(db: Session, consortium_id: int, company_id: int) -> ConsortiumMember | None:
    return db.scalar(select(ConsortiumMember).where(ConsortiumMember.consortium_id == consortium_id,
                                                    ConsortiumMember.company_id == company_id))


def _ensure_match(db: Session, company_id: int, tender_id: int) -> None:
    """Chaque membre voit la fiche de l'appel d'offres, même s'il ne l'avait pas reçue."""
    if not db.scalar(select(Match.id).where(Match.company_id == company_id, Match.tender_id == tender_id)):
        db.add(Match(company_id=company_id, tender_id=tender_id, score=0, reasons=[{"k": "consortium"}], status="saved"))


def create(db: Session, lead: Company, tender: Tender, checklist: list[str]) -> Consortium:
    """Groupement mené par `lead` ; les pièces de la check-list deviennent les tâches du dossier commun."""
    existing = db.scalar(select(Consortium).where(Consortium.tender_id == tender.id, Consortium.lead_company_id == lead.id))
    if existing:
        return existing
    c = Consortium(tender_id=tender.id, lead_company_id=lead.id, name=f"Groupement {lead.name}"[:200])
    db.add(c)
    db.flush()
    db.add(ConsortiumMember(consortium_id=c.id, company_id=lead.id, role="chef_de_file"))
    for item in checklist[:60]:
        db.add(ConsortiumTask(consortium_id=c.id, title=item[:500], assignee_company_id=lead.id))
    _ensure_match(db, lead.id, tender.id)
    db.commit()
    return c


def add_member(db: Session, c: Consortium, company: Company, role: str = "membre") -> ConsortiumMember:
    m = membership(db, c.id, company.id)
    if m:
        return m
    if len(c.members) >= MAX_MEMBERS:
        raise ValueError("full")
    m = ConsortiumMember(consortium_id=c.id, company_id=company.id, role=role if role in ROLES else "membre")
    db.add(m)
    _ensure_match(db, company.id, c.tender_id)
    db.commit()
    return m


def accept_request(db: Session, req: PartnerRequest) -> Consortium | None:
    """La demande acceptée crée (ou complète) le groupement mené par l'entreprise qui a fait la demande."""
    if req.status != "sent":
        raise ValueError("status")
    req.status = "accepted"
    db.commit()
    if not req.tender_id:
        return None
    from .main import checklist_for_company

    tender = db.get(Tender, req.tender_id)
    lead = db.get(Company, req.from_company_id)
    c = create(db, lead, tender, checklist_for_company(tender, lead))
    add_member(db, c, db.get(Company, req.to_company_id))
    return c


def for_company(db: Session, company_id: int) -> list[Consortium]:
    return list(db.scalars(select(Consortium).join(ConsortiumMember).where(ConsortiumMember.company_id == company_id)
                           .order_by(Consortium.id.desc())))


def progress(db: Session, c: Consortium) -> tuple[int, int]:
    tasks = db.scalars(select(ConsortiumTask).where(ConsortiumTask.consortium_id == c.id)).all()
    return sum(t.status == "fait" for t in tasks), len(tasks)


def touch(task: ConsortiumTask) -> None:
    task.updated_at = datetime.now(UTC)
