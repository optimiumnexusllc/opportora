import re

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Company, User

PW = "Yassa-Poulet-2027"


def login(c, email):
    token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/connexion").text).group(1)
    r = c.post("/connexion", data={"email": email, "password": PW, "csrf_token": token}, follow_redirects=False)
    assert r.status_code == 303, r.text


def csrf(c, path):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).text).group(1)


def test_admin_console():
    with TestClient(app) as c:
        for email, name in (("boss@opportora-ops.com", "Opérateur"), ("client@pme-ci.com", "Client PME")):
            c.post("/api/auth/signup", json={"company_name": name, "country": "CI", "email": email, "password": PW})
        with SessionLocal() as db:
            db.scalar(select(User).where(User.email == "boss@opportora-ops.com")).is_admin = True
            db.scalar(select(User).where(User.email == "client@pme-ci.com")).is_admin = False
            db.commit()
            client_company = db.scalar(select(Company).where(Company.name == "Client PME")).id

        login(c, "client@pme-ci.com")
        assert c.get("/admin").status_code == 404  # la console n'existe pas pour un client
        c.cookies.clear()

        login(c, "boss@opportora-ops.com")
        for path in ("/admin", "/admin/entreprises", f"/admin/entreprises/{client_company}", "/admin/appels-offres",
                     "/admin/sources", "/admin/paiements", "/admin/partenariats", "/admin/audit", "/admin/entreprises?q=CI"):
            assert c.get(path).status_code == 200, path

        token = csrf(c, f"/admin/entreprises/{client_company}")
        r = c.post(f"/admin/entreprises/{client_company}/abonnement", data={"plan": "entreprise", "days": "30", "csrf_token": token},
                   follow_redirects=False)
        assert r.status_code == 303
        r = c.post(f"/admin/entreprises/{client_company}/suspension", data={"suspended": "1", "reason": "impayé"},
                   follow_redirects=False)
        assert r.status_code == 403  # sans jeton CSRF
        r = c.post(f"/admin/entreprises/{client_company}/suspension",
                   data={"suspended": "1", "reason": "impayé", "csrf_token": token}, follow_redirects=False)
        assert r.status_code == 303
        with SessionLocal() as db:
            comp = db.get(Company, client_company)
            assert comp.suspended and comp.subscription.plan == "entreprise"
            actions = set(db.scalars(select(AuditLog.action)))
            assert {"admin_subscription", "admin_suspend"} <= actions
        assert c.post("/api/auth/login", json={"email": "client@pme-ci.com", "password": PW}).status_code == 403
