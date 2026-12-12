"""Décision « on y va ou pas » : critères, verdict, lecture des dossiers PDF (texte et scannés)."""
import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import gonogo
from app.db import SessionLocal
from app.main import app
from app.models import Company, Match, Tender, TenderDossier

from .pdfutil import scanned_pdf, text_pdf

PW = "Mafe-Yassa-2027!"
DAO = ["DOSSIER D'APPEL D'OFFRES OUVERT INTERNATIONAL",
       "Les soumissionnaires fourniront une caution de soumission de 3 000 000 FCFA.",
       "Chiffre d'affaires moyen des trois dernieres annees d'au moins 200 000 000 FCFA.",
       "Avoir au moins cinq (5) ans d'experience et realise au moins deux (2) marches similaires.",
       "La visite de site est obligatoire."]


def test_amounts_and_requirements_fr_en():
    assert gonogo.find_amount("caution de 5 000 000 F CFA") == (5_000_000, "XOF")
    assert gonogo.find_amount("bid security of USD 25,000") == (25_000, "USD")
    assert gonogo.find_amount("1,5 milliard FCFA") == (1_500_000_000, "XOF")
    fr = gonogo.extract_requirements("\n".join(DAO))
    assert fr["bid_security_amount"] == 3_000_000 and fr["min_turnover"] == 200_000_000
    assert fr["min_years"] == 5 and fr["min_similar"] == 2 and fr["site_visit"] is True
    en = gonogo.extract_requirements("Bid Security of USD 20,000. Minimum average annual turnover of USD 2 million. "
                                     "At least 3 similar contracts. Minimum of 5 years of experience.")
    assert en == {"bid_security_amount": 20_000, "bid_security_currency": "USD", "min_turnover": 2_000_000,
                  "min_turnover_currency": "USD", "min_years": 5, "min_similar": 3}
    assert gonogo.extract_requirements("Aucune caution de soumission n'est exigée.") == {"bid_security_required": False}


def test_ai_output_is_sanitised():
    dirty = {"min_years": "7", "site_visit": "oui", "key_risks": ["a" * 500], "evil": "<script>", "min_turnover": "abc"}
    clean = gonogo.clean_ai(dirty)
    assert clean == {"min_years": 7, "site_visit": True, "key_risks": ["a" * 200]}


def _company(**kw):
    base = dict(name="Verdict SA", country="SN", currency="XOF", annual_turnover=300_000_000, years_in_business=8,
                similar_contracts=4)
    return Company(**(base | kw))


def _tender(**kw):
    base = dict(country="SN", international=True, amount=150_000_000, currency="XOF", deadline=datetime.now(UTC) + timedelta(days=20))
    return Tender(**(base | kw))


def test_verdicts():
    req = gonogo.extract_requirements("\n".join(DAO))
    v = gonogo.evaluate(_company(), _tender(), req, None, 20)
    assert v.decision == "go" and {c.code: c.status for c in v.criteria}["turnover"] == "ok"
    v = gonogo.evaluate(_company(annual_turnover=50_000_000), _tender(), req, None, 20)
    assert v.decision == "no_go"  # chiffre d'affaires insuffisant
    v = gonogo.evaluate(_company(country="CI"), _tender(international=False), {}, None, 20)
    assert v.decision == "no_go"  # marché réservé aux nationaux
    v = gonogo.evaluate(_company(annual_turnover=None, years_in_business=None), _tender(), req, None, 5)
    assert v.decision == "a_etudier"
    texts = [gonogo.criterion_text(c, "fr") for c in v.criteria]
    assert any("200 000 000 FCFA" in t for t in texts) and any("Seulement 5 jour" in t for t in texts)


def test_read_text_pdf():
    text, pages, ocr = gonogo.read_pdf(text_pdf(DAO * 3))
    assert pages == 1 and not ocr and "caution de soumission" in text
    with pytest.raises(ValueError):
        gonogo.read_pdf(b"pas un pdf")


@pytest.mark.skipif(not gonogo.ocr_available(), reason="tesseract absent")
def test_read_scanned_pdf_with_ocr():
    text, pages, ocr = gonogo.read_pdf(scanned_pdf(DAO))
    assert ocr and pages == 1
    req = gonogo.extract_requirements(text)
    assert req.get("min_years") == 5 and req.get("bid_security_amount") == 3_000_000


def test_upload_dossier_and_decision_page():
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"company_name": "Dossier SN", "country": "SN", "email": "dao@dossier-sn.com",
                                         "password": PW, "accept_terms": True})
        token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/connexion").text).group(1)
        c.post("/connexion", data={"email": "dao@dossier-sn.com", "password": PW, "csrf_token": token})
        with SessionLocal() as db:
            company = db.scalar(select(Company).where(Company.name == "Dossier SN"))
            company.annual_turnover, company.years_in_business, company.similar_contracts = 100_000_000, 10, 5
            t = Tender(fingerprint="gng-1", source_id="t", country="SN", zone="UEMOA", title="Réhabilitation de forages",
                       deadline=datetime.now(UTC) + timedelta(days=30), international=True)
            db.add(t)
            db.flush()
            db.add(Match(company_id=company.id, tender_id=t.id, score=75, reasons=[]))
            db.commit()
            tid, cid = t.id, company.id
        page = c.get(f"/app/ao/{tid}").text
        assert "Faut-il y aller ?" in page and "Critères lus dans l&#39;avis." in page
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        r = c.post(f"/app/ao/{tid}/dossier", data={"csrf_token": token},
                   files={"file": ("DAO.pdf", text_pdf(DAO * 3), "application/pdf")}, follow_redirects=False)
        assert r.status_code == 303
        page = c.get(f"/app/ao/{tid}").text
        assert "Déconseillé" in page and "200 000 000" in page  # 100 M de CA pour 200 M exigés
        assert "DAO.pdf" in page
        with SessionLocal() as db:
            d = db.scalar(select(TenderDossier).where(TenderDossier.company_id == cid))
            assert d.requirements["min_turnover"] == 200_000_000
        r = c.post(f"/app/ao/{tid}/dossier", data={"csrf_token": token},
                   files={"file": ("x.pdf", b"MZ fake", "application/pdf")}, follow_redirects=False)
        assert "dossier=erreur" in r.headers["location"]
        assert "à tenter" in c.get("/app?vue=tous").text or "déconseillé" in c.get("/app?vue=tous").text
