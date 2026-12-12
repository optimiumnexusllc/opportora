import asyncio
from datetime import UTC, datetime, timedelta

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.engines.base import RawTender, Source
from app.main import app
from app.models import Company, PartnerRequest, Subscription
from app.pipeline import match_and_deliver, store_and_analyze


def future(days):
    return datetime.now(UTC) + timedelta(days=days)


def signup(client, **kw):
    r = client.post("/api/auth/signup", json={"password": "Jollof-Lagos-2027", **kw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def set_plan(email_company, plan):
    with SessionLocal() as db:
        c = db.scalar(select(Company).where(Company.name == email_company))
        db.scalar(select(Subscription).where(Subscription.company_id == c.id)).plan = plan
        db.commit()


def test_foreign_company_sees_only_tenders_open_to_it_and_finds_local_partner():
    with TestClient(app) as client:
        # PME ivoirienne volontaire pour des partenariats
        hl = signup(client, company_name="Abidjan Hydro SARL", country="CI", email="dg@abidjanhydro.ci",
                    sectors=["eau_environnement", "btp"], target_countries=["CI"])
        client.put("/api/profile", headers=hl, json={"open_to_partnership": True,
                                                     "partnership_offer": "Entreprise agréée, 40 forages réalisés"})
        # Bureau d'études français
        hf = signup(client, company_name="Hydro Conseil SAS", country="FR", email="contact@hydroconseil.fr",
                    sectors=["eau_environnement"], keywords=["eau potable"])
        me = client.get("/api/me", headers=hf).json()["company"]
        assert me["is_foreign"] and me["currency"] == "EUR" and me["language"] == "fr" and me["target_countries"] == []
        assert client.put("/api/profile", headers=hf, json={"target_countries": ["CI", "SN", "CM"]}).status_code == 200

        raws = [
            RawTender("t", "CI", "UEMOA", "Appel d'offres international ouvert pour l'adduction d'eau potable de 12 villes",
                      url="https://ci/1", deadline=future(30),
                      text="AOI financé par la BAD. Groupement avec une entreprise locale encouragé. Marge de préférence."),
            RawTender("t", "SN", "UEMOA", "Travaux d'adduction d'eau potable réservés aux entreprises de droit sénégalais",
                      url="https://sn/2", deadline=future(30),
                      text="Marché réservé aux entreprises de droit sénégalais."),
            RawTender("t", "CM", "CEMAC", "AONO pour la réhabilitation de réseaux d'eau potable", url="https://cm/3",
                      deadline=future(30)),
        ]
        with SessionLocal() as db:
            tenders = asyncio.run(store_and_analyze(db, raws))
            assert [t.international for t in tenders] == [True, False, None]
            assert tenders[0].local_partner
            match_and_deliver(db, tenders, send=False)

        items = client.get("/api/matches", headers=hf).json()
        by_country = {i["country"]: i for i in items}
        assert set(by_country) == {"CI", "CM"}  # le marché réservé aux Sénégalais est écarté
        ci = by_country["CI"]
        assert ci["score"] > by_country["CM"]["score"]
        assert "ouvert aux entreprises étrangères" in ci["reasons"]
        assert any("apostill" in c for c in ci["checklist"]) and any("groupement" in c.lower() for c in ci["checklist"])

        # Mise en relation avec la PME ivoirienne
        partners = client.get(f"/api/partners?tender_id={ci['id']}", headers=hf).json()
        assert [p["name"] for p in partners] == ["Abidjan Hydro SARL"]
        assert "email" not in partners[0]  # jamais de coordonnées dans l'annuaire
        r = client.post("/api/partners/request", headers=hf, json={"to_company_id": partners[0]["id"], "tender_id": ci["id"],
                                                                   "message": "<b>Bonjour</b>, groupement ?"})
        assert r.status_code == 200
        with SessionLocal() as db:
            assert db.get(PartnerRequest, r.json()["id"]).message.startswith("<b>")  # stocké brut, échappé à l'affichage

        client.cookies.set("opp_session", hl["Authorization"].split()[1])
        page = client.get("/app/partenaires").text
        assert "Hydro Conseil SAS" in page and "&lt;b&gt;Bonjour" in page
        client.cookies.set("opp_session", hf["Authorization"].split()[1])
        assert "Abidjan Hydro SARL" in client.get(f"/app/ao/{ci['id']}").text

        # Formule Essentiel : pas de mise en relation
        set_plan("Hydro Conseil SAS", "essentiel")
        assert client.get(f"/api/partners?tender_id={ci['id']}", headers=hf).json() == []
        assert client.get("/api/plans?country=FR").json()[1]["currency"] == "EUR"


def test_african_company_can_opt_into_world_tenders():
    payload = {"procnotices": [
        {"id": "W1", "project_ctry_name": "Viet Nam", "notice_type": "Request for Expression of Interest",
         "bid_description": "Consultancy services for solar energy feasibility study"},
        {"id": "W2", "project_ctry_name": "Kenya", "notice_type": "Invitation for Bids", "bid_description": "Already covered"},
    ]}
    from app.engines.collector_api import WorldBankCollector

    client_http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)))
    src = Source(id="worldbank-world", name="WB", country="XX", url="https://wb", engine="worldbank", params={"_scope": "world"})
    raws = asyncio.run(WorldBankCollector(client=client_http).collect(src))
    assert [(r.country, r.zone) for r in raws] == [("VN", "MONDE")]

    with TestClient(app) as client:
        h = signup(client, company_name="Dakar Solar Consult", country="SN", email="info@dakarsolar.sn",
                   sectors=["energie", "conseil_etudes"])
        assert client.put("/api/profile", headers=h, json={"scope": "africa_world"}).status_code == 402  # Entreprise seulement
        set_plan("Dakar Solar Consult", "entreprise")
        assert client.put("/api/profile", headers=h, json={"scope": "africa_world"}).status_code == 200
        with SessionLocal() as db:
            tenders = asyncio.run(store_and_analyze(db, raws))
            assert tenders[0].international is True
            match_and_deliver(db, tenders, send=False)
        items = client.get("/api/matches", headers=h).json()
        assert [i["country"] for i in items] == ["VN"]
        assert any("apostill" in c for c in items[0]["checklist"])
