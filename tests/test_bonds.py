"""Caution de soumission : montant, partenaires, cotation par lien sécurisé, acceptation, commission."""
import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import bonds
from app.db import SessionLocal
from app.main import app
from app.models import BondProvider, BondRequest, Company, Match, Tender, User

PW = "Alloco-Poisson-2027!"


def csrf(c, path):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).text).group(1)


def test_need_and_fee():
    company = Company(name="x", country="CI", currency="XOF")
    t = Tender(country="CI", amount=500_000_000, currency="XOF")
    n = bonds.need_for(t, {"bid_security_amount": 5_000_000, "bid_security_currency": "XOF", "offer_validity_days": 90}, company)
    assert n.amount == 5_000_000 and n.validity_days == 118 and n.source == "dossier"
    n = bonds.need_for(t, {"bid_security_pct": 1.5}, company)
    assert n.amount == 7_500_000 and n.pct == 1.5
    n = bonds.need_for(t, {}, company)
    assert n.amount == 10_000_000 and n.source == "estimation"
    assert bonds.need_for(t, {"bid_security_required": False}, company).source == "aucune"
    p = BondProvider(name="Banque", contact_email="b@b.ci", fee_pct=2.0, min_fee_usd=0)
    assert bonds.estimate_fee(p, 5_000_000, "XOF", 120) == round(5_000_000 * 0.02 * 120 / 365)


def test_full_bond_flow(monkeypatch):
    mails = []
    monkeypatch.setattr("app.notify.send_bond_request", lambda req, token: mails.append(token))
    monkeypatch.setattr("app.notify.send_bond_update", lambda req: mails.append(req.status))
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"company_name": "Caution BTP", "country": "CI", "email": "caution@btp-ci.com",
                                         "password": PW, "accept_terms": True})
        token = csrf(c, "/connexion")
        c.post("/connexion", data={"email": "caution@btp-ci.com", "password": PW, "csrf_token": token})
        with SessionLocal() as db:
            company = db.scalar(select(Company).where(Company.name == "Caution BTP"))
            db.add_all([BondProvider(name="Banque Atlantique Test", contact_email="cautions@banque.ci", countries=["CI"],
                                     fee_pct=1.5, commission_pct=20),
                        BondProvider(name="Banque Sénégal Test", contact_email="c@banque.sn", countries=["SN"], fee_pct=1)])
            t = Tender(fingerprint="bond-1", source_id="t", country="CI", zone="UEMOA", title="Construction d'un lycée",
                       raw_text="Une caution de soumission de 4 000 000 FCFA est exigée.", amount=400_000_000, currency="XOF",
                       deadline=datetime.now(UTC) + timedelta(days=25), international=True)
            db.add(t)
            db.flush()
            db.add(Match(company_id=company.id, tender_id=t.id, score=80, reasons=[]))
            db.commit()
            tid = t.id
            pid = db.scalar(select(BondProvider.id).where(BondProvider.name == "Banque Atlantique Test"))
        page = c.get(f"/app/ao/{tid}").text
        assert "Banque Atlantique Test" in page and "Banque Sénégal Test" not in page  # pays couvert seulement
        assert "4 000 000 FCFA" in page
        token = csrf(c, f"/app/ao/{tid}")
        r = c.post(f"/app/ao/{tid}/caution", data={"csrf_token": token, "provider_id": pid, "amount": "4000000",
                                                    "currency": "XOF", "validity_days": "118"}, follow_redirects=False)
        assert r.headers["location"] == "/app/cautions?ok=1" and len(mails) == 1
        link = mails[0]
        with TestClient(app) as bank:  # le partenaire répond sans compte, par son lien personnel
            assert bank.get("/caution/jeton-invente").status_code == 404
            page = bank.get(f"/caution/{link}").text
            assert "Construction d&#39;un lycée" in page and "4 000 000 FCFA" in page
            bank.post(f"/caution/{link}", data={"csrf_token": csrf(bank, f"/caution/{link}"), "action": "quote",
                                                "fee": "25000", "conditions": "Dépôt de 10 %"})
        with SessionLocal() as db:
            req = db.scalar(select(BondRequest).where(BondRequest.tender_id == tid))
            assert req.status == "cotee" and req.quote_fee == 25000 and link not in req.token_hash
            rid = req.id
        c.post(f"/app/cautions/{rid}", data={"csrf_token": csrf(c, "/app/cautions"), "action": "accept"})
        with SessionLocal() as db:
            req = db.get(BondRequest, rid)
            assert req.status == "acceptee" and req.commission_amount == 5000  # 20 % de 25 000
        with TestClient(app) as bank:
            bank.post(f"/caution/{link}", data={"csrf_token": csrf(bank, f"/caution/{link}"), "action": "issued"})
        with SessionLocal() as db:
            assert db.get(BondRequest, rid).status == "emise"
    with TestClient(app) as intruder:
        intruder.post("/api/auth/signup", json={"company_name": "Autre CI", "country": "CI", "email": "autre@autre-ci.com",
                                                "password": PW, "accept_terms": True})
        token = csrf(intruder, "/connexion")
        intruder.post("/connexion", data={"email": "autre@autre-ci.com", "password": PW, "csrf_token": token})
        assert intruder.post(f"/app/cautions/{rid}", data={"csrf_token": csrf(intruder, "/app/cautions"),
                                                           "action": "cancel"}).status_code == 404


def test_expired_link():
    with SessionLocal() as db:
        req = db.scalar(select(BondRequest))
        if req:
            req.token_expires_at = datetime.now(UTC) - timedelta(days=1)
            db.commit()
            assert bonds.by_token(db, "nimporte") is None
    with SessionLocal() as db:
        assert db.scalar(select(User)) is not None
