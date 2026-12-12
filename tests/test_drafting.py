"""Rédaction assistée : modèles préremplis, montant en lettres, export Word, IA, cloisonnement."""
import io
import re
from datetime import UTC, datetime, timedelta

from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import drafting
from app.db import SessionLocal
from app.main import app
from app.models import Company, Draft, Match, Tender

PW = "Yassa-Thieb-2027!"


def csrf(c, path):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).text).group(1)


def test_amount_in_words_and_render():
    assert drafting.amount_in_words(12_500_000, "XOF", "fr") == "douze millions cinq cent mille francs CFA"
    company = Company(name="Rédac SARL", country="SN", currency="XOF", rccm="SN-DKR-2019-B-123")
    tender = Tender(title="Réfection de salles de classe", reference="AON-12/2026", buyer="Mairie de Thiès", currency="XOF")
    f = drafting.defaults(company, tender) | {"signatory_name": "Awa Ndiaye", "amount": "12 500 000", "delay": "4 mois"}
    text = drafting.to_text(drafting.render("lettre_soumission", company, tender, f))
    assert "Awa Ndiaye" in text and "12 500 000 XOF" in text and "douze millions cinq cent mille" in text
    assert "SN-DKR-2019-B-123" in text and "AON-12/2026" in text and "4 mois" in text
    for kind in drafting.KINDS:
        assert drafting.render(kind, company, tender, f)  # chaque modèle se compose
    doc = Document(io.BytesIO(drafting.to_docx(text, "Opportora")))
    assert doc.paragraphs[0].text == "LETTRE DE SOUMISSION" and any("Awa Ndiaye" in p.text for p in doc.paragraphs)


def test_draft_pages_save_download_and_isolation(monkeypatch):
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"company_name": "Rédac SN", "country": "SN", "email": "redac@redac-sn.com",
                                         "password": PW, "accept_terms": True})
        c.post("/connexion", data={"email": "redac@redac-sn.com", "password": PW, "csrf_token": csrf(c, "/connexion")})
        with SessionLocal() as db:
            company = db.scalar(select(Company).where(Company.name == "Rédac SN"))
            t = Tender(fingerprint="draft-1", source_id="t", country="SN", zone="UEMOA", title="Construction de latrines scolaires",
                       buyer="Ministère de l'Éducation", deadline=datetime.now(UTC) + timedelta(days=15), international=True)
            db.add(t)
            db.flush()
            db.add(Match(company_id=company.id, tender_id=t.id, score=70, reasons=[]))
            db.commit()
            tid = t.id
        assert "Lettre de soumission" in c.get(f"/app/ao/{tid}").text
        page = c.get(f"/app/ao/{tid}/redaction/lettre_soumission").text
        assert "LETTRE DE SOUMISSION" in page and "Construction de latrines scolaires" in page
        token = csrf(c, f"/app/ao/{tid}/redaction/lettre_soumission")
        c.post(f"/app/ao/{tid}/redaction/lettre_soumission", data={
            "csrf_token": token, "action": "regenerate", "signatory_name": "Moussa Diop", "amount": "8000000", "currency": "XOF"})
        with SessionLocal() as db:
            d = db.scalar(select(Draft).where(Draft.tender_id == tid))
            assert "Moussa Diop" in d.body and "huit millions" in d.body
        c.post(f"/app/ao/{tid}/redaction/lettre_soumission", data={
            "csrf_token": token, "action": "save", "body": "## LETTRE\nTexte modifié à la main.", "signatory_name": "Moussa Diop"})
        word = c.get(f"/app/ao/{tid}/redaction/lettre_soumission/word")
        assert word.headers["content-type"].startswith("application/vnd.openxmlformats")
        assert any("Texte modifié" in p.text for p in Document(io.BytesIO(word.content)).paragraphs)
        assert c.get(f"/app/ao/{tid}/redaction/inconnu").status_code == 404

        async def fake_ai(company, tender, dossier_text=""):
            return "## 1. Compréhension de la mission\nLe projet vise à doter les écoles de latrines.\n<script>x</script>"

        monkeypatch.setattr(drafting, "enrich_technical", fake_ai)
        monkeypatch.setattr("app.engines.analyzers.resolve_mode", lambda mode=None: "llm")
        token = csrf(c, f"/app/ao/{tid}/redaction/offre_technique")
        c.post(f"/app/ao/{tid}/redaction/offre_technique", data={"csrf_token": token, "action": "ai"})
        with SessionLocal() as db:
            d = db.scalar(select(Draft).where(Draft.tender_id == tid, Draft.kind == "offre_technique"))
            assert d.engine == "ia" and "doter les écoles" in d.body
    with TestClient(app) as other:
        other.post("/api/auth/signup", json={"company_name": "Autre Rédac", "country": "SN", "email": "x@autre-redac.com",
                                             "password": PW, "accept_terms": True})
        other.post("/connexion", data={"email": "x@autre-redac.com", "password": PW, "csrf_token": csrf(other, "/connexion")})
        assert other.get(f"/app/ao/{tid}/redaction/lettre_soumission").status_code == 404
        assert other.get(f"/app/ao/{tid}/redaction/lettre_soumission/word").status_code == 404
