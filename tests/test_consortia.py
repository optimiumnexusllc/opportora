"""Espace de groupement : acceptation d'une demande, membres, répartition des pièces, échanges, cloisonnement."""
import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import Company, Consortium, ConsortiumTask, Match, PartnerRequest, Tender

PW = "Tchep-Djen-2027!"


def csrf(c, path):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).text).group(1)


def login_new(c, email, name, country):
    c.post("/api/auth/signup", json={"company_name": name, "country": country, "email": email, "password": PW,
                                     "accept_terms": True})
    c.cookies.clear()
    c.post("/connexion", data={"email": email, "password": PW, "csrf_token": csrf(c, "/connexion")})


def test_consortium_lifecycle():
    with TestClient(app) as lead, TestClient(app) as partner, TestClient(app) as outsider:
        login_new(lead, "chef@groupe-fr.com", "Ingénierie France", "FR")
        login_new(partner, "local@groupe-ci.com", "BTP Abidjan", "CI")
        login_new(outsider, "autre@groupe-sn.com", "Tiers Sénégal", "SN")
        with SessionLocal() as db:
            fr = db.scalar(select(Company).where(Company.name == "Ingénierie France"))
            ci = db.scalar(select(Company).where(Company.name == "BTP Abidjan"))
            t = Tender(fingerprint="cons-1", source_id="t", country="CI", zone="UEMOA", title="Construction d'un pont à Yamoussoukro",
                       checklist=["Lettre de soumission", "Attestation de régularité fiscale", "Références similaires"],
                       deadline=datetime.now(UTC) + timedelta(days=30), international=True)
            db.add(t)
            db.flush()
            db.add(Match(company_id=fr.id, tender_id=t.id, score=70, reasons=[]))
            db.add(PartnerRequest(from_company_id=fr.id, to_company_id=ci.id, tender_id=t.id, message="Groupement ?"))
            db.commit()
            tid, ci_id = t.id, ci.id
            req_id = db.scalar(select(PartnerRequest.id).where(PartnerRequest.to_company_id == ci.id))
        # le destinataire accepte : le groupement est créé, mené par l'entreprise qui a fait la demande
        assert outsider.post(f"/app/partenaires/{req_id}", data={"csrf_token": csrf(outsider, "/app/partenaires"),
                                                                  "action": "accept"}).status_code == 404
        r = partner.post(f"/app/partenaires/{req_id}", data={"csrf_token": csrf(partner, "/app/partenaires"),
                                                              "action": "accept"}, follow_redirects=False)
        cid = int(r.headers["location"].rsplit("/", 1)[1])
        with SessionLocal() as db:
            c = db.get(Consortium, cid)
            assert len(c.members) == 2 and {m.role for m in c.members} == {"chef_de_file", "membre"}
            assert db.scalar(select(Match).where(Match.company_id == ci_id, Match.tender_id == tid))  # fiche visible
            tasks = db.scalars(select(ConsortiumTask).where(ConsortiumTask.consortium_id == cid)).all()
            assert len(tasks) >= 3
            fiscal = next(x.id for x in tasks if "fiscale" in x.title)
        page = partner.get(f"/app/groupements/{cid}").text
        assert "Construction d&#39;un pont" in page and "Dossier commun" in page
        assert outsider.get(f"/app/groupements/{cid}").status_code == 404
        assert partner.get(f"/app/ao/{tid}").status_code == 200
        # le chef de file confie l'attestation fiscale au partenaire local, qui la marque prête
        token = csrf(lead, f"/app/groupements/{cid}")
        lead.post(f"/app/groupements/{cid}/taches/{fiscal}", data={"csrf_token": token, "assignee": str(ci_id)})
        token = csrf(partner, f"/app/groupements/{cid}")
        partner.post(f"/app/groupements/{cid}/taches/{fiscal}", data={"csrf_token": token, "status": "fait"})
        with SessionLocal() as db:
            task = db.get(ConsortiumTask, fiscal)
            assert task.assignee_company_id == ci_id and task.status == "fait"
        # un membre ne peut pas réattribuer, ni changer le statut du groupement
        other = next(x for x in db.scalars(select(ConsortiumTask).where(ConsortiumTask.consortium_id == cid)) if x.id != fiscal)
        partner.post(f"/app/groupements/{cid}/taches/{other.id}", data={"csrf_token": token, "assignee": str(ci_id)})
        with SessionLocal() as db:
            assert db.get(ConsortiumTask, other.id).assignee_company_id != ci_id
        assert partner.post(f"/app/groupements/{cid}/statut", data={"csrf_token": token, "status": "depose"}).status_code == 403
        # échanges et parts
        partner.post(f"/app/groupements/{cid}/messages", data={"csrf_token": token, "text": "Attestation déposée."})
        assert "Attestation déposée." in lead.get(f"/app/groupements/{cid}").text
        with SessionLocal() as db:
            member = next(m for m in db.get(Consortium, cid).members if m.company_id == ci_id)
            mid = member.id
        token = csrf(lead, f"/app/groupements/{cid}")
        lead.post(f"/app/groupements/{cid}/membres", data={"csrf_token": token, "member_id": str(mid), "share_pct": "40"})
        lead.post(f"/app/groupements/{cid}/statut", data={"csrf_token": token, "status": "depose"})
        with SessionLocal() as db:
            c = db.get(Consortium, cid)
            assert c.status == "depose" and next(m for m in c.members if m.id == mid).share_pct == 40
            assert db.scalar(select(Match.status).where(Match.company_id == ci_id, Match.tender_id == tid)) == "applied"
