"""Coffre-fort : dépôt chiffré, cloisonnement, reconnaissance dans les check-lists, expiration."""
import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import vault
from app.db import SessionLocal
from app.main import app
from app.models import Company, CompanyDocument, Match, Tender

PW = "Garba-Attieke-2027!"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def csrf(c, path):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).text).group(1)


def account(c, email, name):
    c.post("/api/auth/signup", json={"company_name": name, "country": "CI", "email": email, "password": PW, "accept_terms": True})
    c.cookies.clear()
    token = csrf(c, "/connexion")
    assert c.post("/connexion", data={"email": email, "password": PW, "csrf_token": token}, follow_redirects=False).status_code == 303


def test_detect_kind_in_checklists():
    assert vault.detect_kind("Attestation de régularité fiscale de moins de 3 mois") == "attestation_fiscale"
    assert vault.detect_kind("Attestation CNPS à jour") == "attestation_sociale"
    assert vault.detect_kind("Tax clearance certificate") == "attestation_fiscale"
    assert vault.detect_kind("Copie du RCCM") == "registre_commerce"
    assert vault.detect_kind("Caution de soumission de 2 %") is None
    assert vault.detect_kind("Offre financière détaillée") is None


def test_upload_encrypted_isolated_and_recognised():
    with TestClient(app) as c:
        account(c, "coffre@btp-ci.com", "Coffre BTP")
        r = c.post("/app/coffre", data={"csrf_token": csrf(c, "/app/coffre"), "kind": "attestation_fiscale",
                                        "issued_at": datetime.now(UTC).strftime("%Y-%m-%d")},
                   files={"file": ("attestation.pdf", PDF, "application/pdf")}, follow_redirects=False)
        assert r.headers["location"] == "/app/coffre?ok=1"
        # un fichier exécutable déguisé en PDF est refusé (contrôle du contenu, pas du nom)
        r = c.post("/app/coffre", data={"csrf_token": csrf(c, "/app/coffre"), "kind": "statuts"},
                   files={"file": ("statuts.pdf", b"MZ\x90\x00fake", "application/pdf")}, follow_redirects=False)
        assert "error=type" in r.headers["location"]
        with SessionLocal() as db:
            company = db.scalar(select(Company).where(Company.name == "Coffre BTP"))
            doc = db.scalar(select(CompanyDocument).where(CompanyDocument.company_id == company.id))
            assert PDF not in doc.data_enc and vault.read_document(doc) == PDF  # chiffré en base
            assert doc.expires_at is not None  # validité usuelle de 90 jours appliquée
            doc_id = doc.id
            t = Tender(fingerprint="vault-1", source_id="t", country="CI", zone="UEMOA", title="Travaux de voirie",
                       checklist=["Attestation de régularité fiscale", "Attestation CNPS", "Offre financière"],
                       deadline=datetime.now(UTC) + timedelta(days=20))
            db.add(t)
            db.flush()
            db.add(Match(company_id=company.id, tender_id=t.id, score=80, reasons=[]))
            db.commit()
            tid = t.id
        got = c.get(f"/app/coffre/{doc_id}/fichier")
        assert got.content == PDF and got.headers["x-content-type-options"] == "nosniff"
        page = c.get(f"/app/ao/{tid}").text
        assert "Dans votre coffre-fort" in page and "1 pièce(s) prête(s) sur 3" in page
        assert "Absente du coffre-fort" in page
        # cocher une autre pièce : le total compte aussi la pièce reconnue dans le coffre-fort
        r = c.post(f"/app/ao/{tid}/piece", data={"csrf_token": csrf(c, f"/app/ao/{tid}"), "item": "2", "done": "1"},
                   headers={"x-requested-with": "fetch"})
        assert r.json() == {"done": 2, "total": 3}

    with TestClient(app) as other:
        account(other, "intrus@autre-ci.com", "Intrus SARL")
        assert other.get(f"/app/coffre/{doc_id}/fichier").status_code == 404
        assert other.post(f"/app/coffre/{doc_id}/supprimer", data={"csrf_token": csrf(other, "/app/coffre")},
                          follow_redirects=False).status_code == 404


def test_expiry_states_and_reminder(monkeypatch):
    now = datetime.now(UTC)
    with SessionLocal() as db:
        company = Company(name="Expiration SA", country="SN", currency="XOF", notify_email="exp@exp-sn.com")
        db.add(company)
        db.commit()
        old = vault.add_document(db, company, "attestation_sociale", "cnss.pdf", PDF, now - timedelta(days=100))
        soon = vault.add_document(db, company, "attestation_fiscale", "f.pdf", PDF, expires_at=now + timedelta(days=5))
        assert vault.doc_state(old) == "expire" and vault.doc_state(soon) == "bientot"
        st = vault.checklist_status([soon], ["Attestation fiscale"], now + timedelta(days=30))
        assert st[0].state == "expire_avant"  # valide aujourd'hui, mais pas à la date limite
        sent = []
        monkeypatch.setattr("app.notify.send_vault_reminder", lambda c, docs: sent.append(len(docs)))
        from app import pipeline

        assert pipeline.send_reminders(db)["vault_reminders"] >= 1
        assert pipeline.send_reminders(db)["vault_reminders"] == 0
        assert sent


def test_account_deletion_removes_vault():
    from app.main import delete_user_account
    from app.models import User

    with TestClient(app) as c:
        account(c, "efface@coffre-ci.com", "Efface SARL")
        c.post("/app/coffre", data={"csrf_token": csrf(c, "/app/coffre"), "kind": "statuts"},
               files={"file": ("s.pdf", PDF, "application/pdf")})
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "efface@coffre-ci.com"))
        cid = user.company_id
        delete_user_account(db, user)
        assert db.scalar(select(CompanyDocument).where(CompanyDocument.company_id == cid)) is None
