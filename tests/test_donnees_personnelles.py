"""Données personnelles : export (accès et portabilité), durées de conservation appliquées, politique de
confidentialité fidèle au produit, en français et en anglais."""
import json
import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import privacy
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Company, RefreshToken, RevokedSession, User, WaMessage

PW = "Placali-Kedjenou-2027"


def csrf(c, path):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).text).group(1)


def test_export_requires_password_and_contains_only_own_company():
    with TestClient(app) as c:
        for email, name in (("export@a.ci", "Export A"), ("autre@b.ci", "Autre B")):
            assert c.post("/api/auth/signup", json={"company_name": name, "country": "CI", "email": email, "password": PW,
                                                    "accept_terms": True}).status_code == 200
        c.cookies.clear()
        c.post("/connexion", data={"email": "export@a.ci", "password": PW, "csrf_token": csrf(c, "/connexion")})
        token = csrf(c, "/app/securite")
        refused = c.post("/app/securite/export", data={"csrf_token": token, "password": "mauvais"}, follow_redirects=False)
        assert refused.status_code == 303 and "error=export" in refused.headers["location"]
        r = c.post("/app/securite/export", data={"csrf_token": token, "password": PW})
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        data = json.loads(r.content)
    assert data["format"] == "opportora-export-1" and data["company"]["name"] == "Export A"
    assert [u["email"] for u in data["users"]] == ["export@a.ci"]
    assert "Autre B" not in r.text and "password_hash" not in r.text and "totp_secret" not in r.text
    for key in ("followed_tenders", "vault_documents", "tender_dossiers", "drafts", "payments", "whatsapp_messages",
                "security_log", "retention_days"):
        assert key in data, key
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "data_export"))


def test_purge_applies_the_published_retention_periods():
    now = datetime.now(UTC)
    with SessionLocal() as db:
        co = Company(name="Purge SARL", country="SN", notify_email="")
        db.add(co)
        db.flush()
        u = User(email="purge@sn.test", password_hash="x", company_id=co.id)
        db.add(u)
        db.flush()
        db.add_all([
            AuditLog(action="ancien", at=now - timedelta(days=privacy.RETENTION["audit"] + 1)),
            AuditLog(action="recent", at=now - timedelta(days=10)),
            WaMessage(wa_id="vieux-message", phone="221700000000", text="x",
                      created_at=now - timedelta(days=privacy.RETENTION["whatsapp"] + 1)),
            WaMessage(wa_id="message-recent", phone="221700000000", text="x", created_at=now),
            RefreshToken(user_id=u.id, token_hash="h-vieux", family="f",
                         expires_at=now - timedelta(days=privacy.RETENTION["refresh_expired"] + 1)),
            RevokedSession(jti="expiree", expires_at=now - timedelta(hours=1)),
        ])
        db.commit()
        out = privacy.purge(db)
        assert out["audit"] >= 1 and out["whatsapp"] >= 1 and out["refresh"] >= 1 and out["sessions"] >= 1
        assert not db.scalar(select(AuditLog).where(AuditLog.action == "ancien"))
        assert db.scalar(select(AuditLog).where(AuditLog.action == "recent"))
        assert not db.scalar(select(WaMessage).where(WaMessage.wa_id == "vieux-message"))
        assert db.scalar(select(WaMessage).where(WaMessage.wa_id == "message-recent"))


def test_privacy_policy_describes_the_product_in_french_and_english():
    with TestClient(app) as c:
        fr = c.get("/confidentialite").text
        en = c.get("/confidentialite?lang=en").text
    for needle in ("Coffre-fort", "intelligence artificielle", "WhatsApp", "caution", "groupement", "Cookies",
                   "Télécharger mes données", f"{privacy.RETENTION['whatsapp']} jours", "ARTCI", "clauses contractuelles"):
        assert needle in fr, needle
    assert "<h1>Privacy policy</h1>" in en and "Last updated" in en and '<html lang="en"' in en
    for needle in ("Vault", "Artificial intelligence provider", "Download my data", "standard contractual clauses"):
        assert needle in en, needle
