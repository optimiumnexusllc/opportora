import re

import pyotp
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import notify
from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Company, User
from app.security import decrypt, limiter

PW = "Mafe-Thieb-2027"



USED_CODES: set[str] = set()


def totp_next(secret: str, _step: int = 0) -> str:
    """Un code encore valide qui n'a pas déjà servi : chaque code ne sert qu'une fois."""
    import time

    for step in (0, 1, -1):
        code = pyotp.TOTP(secret).at(time.time() + 30 * step)
        if code not in USED_CODES:
            USED_CODES.add(code)
            return code
    raise AssertionError("aucun code disponible")

def csrf_of(client, path="/connexion"):
    html = client.get(path).text
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def signup(client, email, company="Sécu SARL", country="SN"):
    r = client.post("/api/auth/signup", json={"company_name": company, "country": country, "email": email, "password": PW})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_security_headers_and_password_policy():
    with TestClient(app) as c:
        r = c.get("/")
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
        assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
        bad = c.post("/api/auth/signup", json={"company_name": "X", "country": "SN", "email": "x@y.sn", "password": "password123"})
        assert bad.status_code == 400


def test_csrf_is_required_on_web_forms():
    with TestClient(app) as c:
        signup(c, "csrf@test.sn")
        r = c.post("/connexion", data={"email": "csrf@test.sn", "password": PW}, follow_redirects=False)
        assert r.status_code == 403  # pas de jeton
        token = csrf_of(c)
        r = c.post("/connexion", data={"email": "csrf@test.sn", "password": PW, "csrf_token": token}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/app"
        r = c.post("/app/profil", data={"keywords": "x"}, follow_redirects=False)
        assert r.status_code == 403  # formulaire forgé sans jeton


def test_account_lockout_after_repeated_failures():
    limiter().reset("login-fail:lock@test.sn")
    with TestClient(app) as c:
        signup(c, "lock@test.sn")
        for _ in range(5):
            assert c.post("/api/auth/login", json={"email": "lock@test.sn", "password": "Wrong-Password-1"}).status_code == 401
        r = c.post("/api/auth/login", json={"email": "lock@test.sn", "password": PW})
        assert r.status_code == 429  # verrouillé même avec le bon mot de passe
        with SessionLocal() as db:
            assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "login_failed")) >= 5
    limiter().reset("login-fail:lock@test.sn")


def test_two_factor_and_mobile_tokens_with_rotation():
    with TestClient(app) as c:
        signup(c, "2fa@test.sn")
        token = csrf_of(c)
        c.post("/connexion", data={"email": "2fa@test.sn", "password": PW, "csrf_token": token})
        assert "QR code" in c.get("/app/securite").text
        with SessionLocal() as db:
            secret = decrypt(db.scalar(select(User).where(User.email == "2fa@test.sn")).totp_secret_enc)
        token = csrf_of(c, "/app/securite")
        first_code = totp_next(secret)
        r = c.post("/app/securite/2fa", data={"code": first_code, "csrf_token": token}, follow_redirects=False)
        assert r.status_code == 303

        # Mobile : le code 2FA est exigé
        assert c.post("/api/auth/token", json={"email": "2fa@test.sn", "password": PW}).status_code == 401
        # le code qui vient de servir à activer la double authentification ne peut pas resservir
        replay = c.post("/api/auth/token", json={"email": "2fa@test.sn", "password": PW, "totp_code": first_code})
        assert replay.status_code == 401
        r = c.post("/api/auth/token", json={"email": "2fa@test.sn", "password": PW, "totp_code": totp_next(secret, 1),
                                            "device": "Pixel 9"})
        assert r.status_code == 200
        tok = r.json()
        assert c.get("/api/me", headers={"Authorization": f"Bearer {tok['access_token']}"}).status_code == 200

        r2 = c.post("/api/auth/refresh", json={"refresh_token": tok["refresh_token"]})
        assert r2.status_code == 200 and r2.json()["refresh_token"] != tok["refresh_token"]
        # réutilisation de l'ancien jeton : vol présumé → toute la famille est révoquée
        assert c.post("/api/auth/refresh", json={"refresh_token": tok["refresh_token"]}).status_code == 401
        assert c.post("/api/auth/refresh", json={"refresh_token": r2.json()["refresh_token"]}).status_code == 401

        # Connexion web avec 2FA en deux étapes
        c.cookies.clear()
        token = csrf_of(c)
        r = c.post("/connexion", data={"email": "2fa@test.sn", "password": PW, "csrf_token": token}, follow_redirects=False)
        assert r.headers["location"] == "/connexion/2fa"
        token = csrf_of(c, "/connexion/2fa")
        r = c.post("/connexion/2fa", data={"code": "000000", "csrf_token": token}, follow_redirects=False)
        assert r.status_code == 200 and "notice error" in r.text
        r = c.post("/connexion/2fa", data={"code": totp_next(secret, -1), "csrf_token": token}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/app"


def test_password_reset_and_logout_everywhere(monkeypatch):
    sent = {}
    monkeypatch.setattr(notify, "send_password_reset", lambda user, token: sent.setdefault("token", token))
    with TestClient(app) as c:
        old = signup(c, "reset@test.sn")
        token = csrf_of(c, "/mot-de-passe-oublie")
        r = c.post("/mot-de-passe-oublie", data={"email": "reset@test.sn", "csrf_token": token})
        unknown = c.post("/mot-de-passe-oublie", data={"email": "nobody@test.sn", "csrf_token": token})
        assert r.text.count('role="status"') == unknown.text.count('role="status"') == 1  # aucune fuite d'information
        token = csrf_of(c, f"/reinitialiser?token={sent['token']}")
        r = c.post("/reinitialiser", data={"token": sent["token"], "password": "Nouveau-Mot-2027", "csrf_token": token},
                   follow_redirects=False)
        assert r.status_code == 303
        assert c.get("/api/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401  # anciennes sessions fermées
        r = c.post("/reinitialiser", data={"token": sent["token"], "password": "Encore-Autre-2027", "csrf_token": token})
        assert "notice error" in r.text  # lien à usage unique
        assert c.post("/api/auth/login", json={"email": "reset@test.sn", "password": "Nouveau-Mot-2027"}).status_code == 200


def test_suspended_company_and_admin_requires_2fa_in_production(monkeypatch):
    with TestClient(app) as c:
        tok = signup(c, "susp@test.sn", company="Suspendue SARL")
        with SessionLocal() as db:
            db.scalar(select(Company).where(Company.name == "Suspendue SARL")).suspended = True
            db.commit()
        assert c.get("/api/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 403
        assert c.post("/api/auth/login", json={"email": "susp@test.sn", "password": PW}).status_code == 403

        admin_tok = c.post("/api/auth/login", json={"email": "admin2fa@test.sn", "password": PW}).json().get("token")
        if not admin_tok:
            admin_tok = signup(c, "admin2fa@test.sn", company="Admin Co")
        with SessionLocal() as db:
            db.scalar(select(User).where(User.email == "admin2fa@test.sn")).is_admin = True
            db.commit()
        h = {"Authorization": f"Bearer {admin_tok}"}
        assert c.get("/api/admin/stats", headers=h).status_code == 200
        monkeypatch.setattr(get_settings(), "environment", "production")
        assert c.get("/api/admin/stats", headers=h).status_code == 403  # 2FA obligatoire en production


def test_mobile_devices_logout_and_api_cookie_guard():
    with TestClient(app) as c:
        signup(c, "mobile@test.sn")
        tok = c.post("/api/auth/token", json={"email": "mobile@test.sn", "password": PW, "device": "iPhone"}).json()
        h = {"Authorization": f"Bearer {tok['access_token']}"}
        assert c.post("/api/devices", headers=h, json={"token": "not-a-push-token"}).status_code == 400
        assert c.post("/api/devices", headers=h, json={"token": "ExponentPushToken[abc123]", "platform": "ios"}).status_code == 200
        assert c.post("/api/auth/logout", json={"refresh_token": tok["refresh_token"]}).status_code == 200
        assert c.post("/api/auth/refresh", json={"refresh_token": tok["refresh_token"]}).status_code == 401
        # cookie de session : lecture seule sur l'API (mutations réservées aux jetons Bearer)
        token = csrf_of(c)
        c.post("/connexion", data={"email": "mobile@test.sn", "password": PW, "csrf_token": token})
        assert c.get("/api/me").status_code == 200
        assert c.put("/api/profile", json={"keywords": ["x"]}).status_code == 401
        assert c.put("/api/profile", headers=h, json={"keywords": ["x"]}).status_code == 200


def test_production_refuses_placeholder_secret(monkeypatch):
    import asyncio

    import pytest

    from app.main import app as application
    from app.main import lifespan

    s = get_settings()
    monkeypatch.setattr(s, "environment", "production")
    for bad in ("remplacez-par-une-longue-chaine-aleatoire-de-48-caracteres-min", "a" * 64, "court"):
        monkeypatch.setattr(s, "secret_key", bad)

        async def start():
            async with lifespan(application):
                pass

        with pytest.raises(RuntimeError):
            asyncio.run(start())
