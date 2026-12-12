import asyncio
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.engines.base import RawTender
from app.main import app
from app.pipeline import match_and_deliver, store_and_analyze


def future(days):
    return datetime.now(UTC) + timedelta(days=days)


def test_full_flow():
    with TestClient(app) as client:
        r = client.post("/api/auth/signup", json={
            "company_name": "Kouassi Informatique SARL", "country": "CI", "email": "dg@kouassi.ci",
            "password": "Kente-Baoule-2027", "sectors": ["informatique"], "keywords": ["serveur"],
        })
        assert r.status_code == 200, r.text
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        me = client.get("/api/me", headers=h).json()
        assert me["subscription"]["status"] == "trial"
        from sqlalchemy import select

        from app.models import User
        with SessionLocal() as db:  # l'opérateur de la plateforme
            db.scalar(select(User).where(User.email == "dg@kouassi.ci")).is_admin = True
            db.commit()

        # Formule Pro en essai : 5 pays max
        assert client.put("/api/profile", headers=h, json={"target_countries": ["CI", "SN", "BF", "ML", "CM", "NG"]}).status_code == 402
        assert client.put("/api/profile", headers=h, json={"target_countries": ["CI", "SN"], "excluded_keywords": ["véhicule"]}).status_code == 200

        raws = [
            RawTender("t", "CI", "UEMOA", "Acquisition de serveurs et d'équipements réseau pour le CHU",
                      url="https://x/1", deadline=future(15), text="Caution de soumission. RCCM. Attestation CNPS."),
            RawTender("t", "SN", "UEMOA", "Travaux de construction d'un bâtiment administratif", url="https://x/2", deadline=future(20)),
            RawTender("t", "CM", "CEMAC", "Fourniture d'ordinateurs portables", url="https://x/3", deadline=future(20)),
            RawTender("t", "CI", "UEMOA", "Acquisition de véhicules et de matériel informatique", url="https://x/4", deadline=future(20)),
            RawTender("t", "CI", "UEMOA", "Logiciel de gestion — date passée", url="https://x/5", deadline=future(-2)),
        ]
        with SessionLocal() as db:
            tenders = asyncio.run(store_and_analyze(db, raws))
            assert len(tenders) == 5
            assert asyncio.run(store_and_analyze(db, raws)) == []  # dédoublonnage
            stats = match_and_deliver(db, tenders, send=False)
            assert stats["matches"] == 1  # BTP, Cameroun hors cible, exclusion « véhicule », date passée : écartés

        items = client.get("/api/matches", headers=h).json()
        assert len(items) == 1 and "serveurs" in items[0]["title"]
        assert any("Caution" in c for c in items[0]["checklist"])
        assert client.patch(f"/api/matches/{items[0]['match_id']}?status=saved", headers=h).status_code == 200

        # Pages web
        assert "Chaque matin" in client.get("/").text
        assert "Every morning" in client.get("/?lang=en").text
        client.cookies.set("sika_session", h["Authorization"].split()[1])
        dash = client.get("/app")
        assert dash.status_code == 200 and "serveurs" in dash.text
        assert "Check-list" in client.get(f"/app/ao/{items[0]['id']}").text
        assert client.get("/app/profil").status_code == 200
        assert "35 000" in client.get("/app/abonnement").text

        # Paiement en mode démo (CinetPay non configuré)
        r = client.post("/api/billing/checkout?plan=pro", headers=h)
        assert r.status_code == 200 and r.json()["transaction_id"].startswith("SKT-")
        assert client.get("/api/admin/stats", headers=h).json()["matches"] == 1


def test_other_tenant_cannot_read():
    with TestClient(app) as client:
        r = client.post("/api/auth/signup", json={"company_name": "Autre", "country": "SN", "email": "a@b.sn", "password": "Atieke-Garba-2027"})
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        assert client.get("/api/matches", headers=h).json() == []
        assert client.get("/api/tenders/1", headers=h).status_code == 404
        assert client.get("/api/admin/stats", headers=h).status_code == 403


def test_anglophone_company_gets_english():
    with TestClient(app) as client:
        r = client.post("/api/auth/signup", json={"company_name": "Lagos Solar Ltd", "country": "NG", "email": "ceo@lagossolar.ng",
                                                  "password": "Jollof-Lagos-2027", "sectors": ["energie"],
                                                  "target_countries": ["NG", "GH"], "language": "en"})
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        me = client.get("/api/me", headers=h).json()["company"]
        assert me["currency"] == "NGN" and me["language"] == "en"
        client.put("/api/profile", headers=h, json={"max_amount": 2_000_000_000})  # 2 milliards NGN ≈ 1,3 M USD
        raws = [
            RawTender("t", "NG", "CEDEAO", "Supply and installation of solar mini-grids in 20 rural communities",
                      url="https://ng/1", text="Budget NGN 450,000,000. Bid security required. Tax clearance certificate. "
                      "Bids must be delivered not later than " + future(20).strftime("%B %d, %Y")),
            RawTender("t", "GH", "CEDEAO", "Construction of solar power plant 50MW", url="https://gh/2",
                      text="Estimated cost USD 60,000,000", deadline=future(30)),
        ]
        with SessionLocal() as db:
            tenders = asyncio.run(store_and_analyze(db, raws))
            assert tenders[0].currency == "NGN" and tenders[0].amount == 450_000_000
            assert tenders[0].deadline is not None
            match_and_deliver(db, tenders, send=False)
        items = client.get("/api/matches", headers=h).json()
        assert [i["country"] for i in items] == ["NG"]  # le marché à 60 M USD dépasse la capacité
        assert items[0]["summary"].startswith("Subject:")
        assert any("Bid security" in c for c in items[0]["checklist"])
        plans = client.get("/api/plans?country=NG").json()
        assert plans[0]["currency"] in ("USD", "NGN")
