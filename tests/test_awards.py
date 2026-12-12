"""Base des attributions : collecte Banque mondiale et OCDS, import, statistiques, prix de référence, accès."""
import asyncio
import re

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import awards
from app.db import SessionLocal
from app.main import app
from app.models import Award, Subscription, Tender, User

PW = "Kedjenou-Foutou-2027!"
WB = [{"borrower_country": "Senegal", "borrower_country_code": "SN", "project_name": "Projet d'électrification rurale",
       "contract_description": f"Fourniture et installation de systèmes solaires lot {i}", "supplier": s,
       "supplier_country_code": "FR", "total_contract_amount_usd": str(a), "contract_signing_date": f"2026-10-0{i + 1}T00:00:00.000",
       "wb_contract_number": f"SN-WB-{i}", "procurement_method": "Request for Bids", "project_id": "P1"}
      for i, (s, a) in enumerate([("SolarAfrica SA", 400000), ("SolarAfrica SA", 520000), ("Sahel Energie", 610000),
                                  ("Lumière Plus", 380000), ("SolarAfrica SA", 450000)])]
WB.append({"borrower_country": "Peru", "borrower_country_code": "PE", "contract_description": "hors Afrique",
           "total_contract_amount_usd": "1"})


def test_fetch_worldbank_awards():
    def handler(request):
        assert "contract_signing_date" in request.url.params["$where"]
        return httpx.Response(200, json=WB)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rows = asyncio.run(awards.fetch_worldbank(client=client))
    assert len(rows) == 5 and rows[0].country == "SN" and rows[0].amount == 400000 and rows[0].currency == "USD"
    with SessionLocal() as db:
        assert awards.save(db, "worldbank", rows) == 5
        assert awards.save(db, "worldbank", rows) == 0  # pas de doublon


def test_ocds_awards_and_import():
    release = {"ocid": "ocds-za-1", "buyer": {"name": "Department of Health"}, "tender": {"title": "Medical equipment"},
               "awards": [{"id": "A1", "status": "active", "date": "2026-09-10", "value": {"amount": 2500000, "currency": "ZAR"},
                           "suppliers": [{"name": "MedSupply (Pty) Ltd"}]}]}
    rows = awards.from_ocds([release], "ZA")
    assert rows[0].supplier == "MedSupply (Pty) Ltd" and rows[0].amount == 2_500_000 and rows[0].currency == "ZAR"
    csv = ("Objet;Attributaire;Autorité contractante;Montant;Date d'attribution\n"
           "Construction d'un dispensaire à Bouaké;BTP Ivoire SARL;Ministère de la Santé;185 000 000;12/09/2026\n").encode()
    rows = awards.read_table("pv.csv", csv, "CI")
    assert rows[0].supplier == "BTP Ivoire SARL" and rows[0].amount == 185_000_000 and rows[0].country == "CI"
    with SessionLocal() as db:
        assert awards.save(db, "journal-ci", rows) == 1
        a = db.scalar(select(Award).where(Award.supplier == "BTP Ivoire SARL"))
        assert a.currency == "XOF" and a.amount_usd and "btp" in a.categories


def test_stats_and_benchmark():
    with SessionLocal() as db:
        if not db.scalar(select(Award).where(Award.source == "worldbank")):
            test_fetch_worldbank_awards()
        rows = awards.search(db, country="SN", sector="energie")
        s = awards.stats(rows)
        assert s["count"] >= 5 and s["top_suppliers"][0]["name"] == "SolarAfrica SA" and s["top_suppliers"][0]["wins"] == 3
        assert 400000 <= s["median_usd"] <= 520000
        t = Tender(country="SN", categories=["energie"], title="Kits solaires")
        bench = awards.benchmark(db, t)
        assert bench["scope"] == "country" and bench["count"] >= 5
        assert awards.benchmark(db, Tender(country="SN", categories=[], title="x")) is None


def test_awards_page_and_plan_gate():
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"company_name": "Veille Prix", "country": "SN", "email": "prix@veille-sn.com",
                                         "password": PW, "accept_terms": True})
        token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/connexion").text).group(1)
        c.post("/connexion", data={"email": "prix@veille-sn.com", "password": PW, "csrf_token": token})
        page = c.get("/app/attributions?pays=SN&secteur=energie").text
        assert "SolarAfrica SA" in page or "Aucune attribution" in page
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.email == "prix@veille-sn.com"))
            db.scalar(select(Subscription).where(Subscription.company_id == user.company_id)).plan = "essentiel"
            db.commit()
        assert "Inclus dans les formules Pro" in c.get("/app/attributions").text
        assert c.get("/admin/attributions").status_code == 404
