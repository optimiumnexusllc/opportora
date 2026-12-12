import re

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app, brand_parts
from app.models import Company, Match, User

PW = "Garba-Attieke-2027"


def test_brand_highlights_gold():
    assert brand_parts("Opportora", "or") == ("Opp", "or", "tora")
    assert brand_parts("Opportora", "") == ("Opportora", "", "")
    with TestClient(app) as c:
        html = c.get("/").text
        assert 'class="logo"' in html and 'Opp<span class="acc">or</span>tora' in html
        assert "OPTIMIUM NEXUS LLC" in html and "/static/favicon.svg" in html
        assert c.get("/static/favicon.svg").status_code == 200


def test_legal_pages():
    with TestClient(app) as c:
        for path, marker in (("/mentions-legales", "10548558"), ("/cgu", "Delaware"), ("/confidentialite", "Vos droits")):
            r = c.get(path)
            assert r.status_code == 200 and marker in r.text, path


def test_account_deletion_erases_company_data():
    with TestClient(app) as c:
        r = c.post("/api/auth/signup", json={"company_name": "Éphémère SARL", "country": "BJ", "email": "bye@ephemere.bj",
                                              "password": PW, "keywords": ["secret"]})
        assert r.status_code == 200
        token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/connexion").text).group(1)
        c.post("/connexion", data={"email": "bye@ephemere.bj", "password": PW, "csrf_token": token})
        token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/app/securite").text).group(1)
        r = c.post("/app/securite/supprimer-compte", data={"password": "mauvais", "confirm": "SUPPRIMER", "csrf_token": token},
                   follow_redirects=False)
        assert r.headers["location"] == "/app/securite?error=delete"
        r = c.post("/app/securite/supprimer-compte", data={"password": PW, "confirm": "SUPPRIMER", "csrf_token": token},
                   follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/?compte=supprime")
        with SessionLocal() as db:
            assert db.scalar(select(User).where(User.email == "bye@ephemere.bj")) is None
            comp = db.scalar(select(Company).where(Company.notify_email == "bye@ephemere.bj"))
            assert comp is None
            gone = db.scalars(select(Company).where(Company.name == "(supprimée)")).all()
            assert gone and all(g.keywords == [] and g.suspended for g in gone)
            assert db.scalar(select(Match).where(Match.company_id == gone[-1].id)) is None
        assert c.post("/api/auth/login", json={"email": "bye@ephemere.bj", "password": PW}).status_code == 401
