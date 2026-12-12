"""Plans de passation : lecture CSV, Excel et PDF, rapprochement, alerte anticipée, lien avec l'avis publié."""
import io
import re
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import billing, pipeline, plans
from app.db import SessionLocal
from app.main import app
from app.models import Company, PlanMatch, PlannedProcurement, Tender, User

from .pdfutil import text_pdf

YEAR = datetime.now(UTC).year + 1
CSV = (f"Plan de passation {YEAR} - Ministère de l'Énergie\n"
       "N°;Objet du marché;Autorité contractante;Mode de passation;Montant prévisionnel (FCFA);Date de lancement\n"
       f"1;Fourniture et installation de mini-centrales solaires rurales;Ministère de l'Énergie;AOO;850 000 000;15/03/{YEAR}\n"
       f"2;Acquisition de véhicules de liaison;Ministère de l'Énergie;AON;120 000 000;mars {YEAR}\n"
       f"3;Recrutement d'un cabinet pour l'audit des comptes;Ministère de l'Énergie;DRP;30 000 000;T2 {YEAR}\n"
       "4;court;X;AOO;1;\n").encode()
PW = "Thiou-Mafe-2027!"


def test_parse_dates():
    assert plans.parse_date("15/03/2027") == datetime(2027, 3, 15, tzinfo=UTC)
    assert plans.parse_date("mars 2027") == datetime(2027, 3, 15, tzinfo=UTC)
    assert plans.parse_date("T2 2027") == datetime(2027, 5, 15, tzinfo=UTC)
    assert plans.parse_date("2e trimestre", 2027) == datetime(2027, 5, 15, tzinfo=UTC)
    assert plans.parse_date("April 2027") == datetime(2027, 4, 15, tzinfo=UTC)
    assert plans.parse_date("") is None


def test_read_csv_excel_pdf():
    rows, engine = plans.read_file("ppm.csv", CSV, YEAR)
    assert engine == "csv" and len(rows) == 3
    assert rows[0].amount == 850_000_000 and rows[0].method == "AOO" and rows[0].launch.month == 3
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Intitulé", "Structure", "Budget", "Date prévue"])
    ws.append(["Construction d'un centre de santé à Kaolack", "Ministère de la Santé", 450_000_000, datetime(YEAR, 6, 1)])
    buf = io.BytesIO()
    wb.save(buf)
    rows, engine = plans.read_file("ppm.xlsx", buf.getvalue(), YEAR)
    assert engine == "excel" and rows[0].amount == 450_000_000 and rows[0].launch.month == 6
    pdf = text_pdf([f"1 Rehabilitation de la route Thies-Touba section nord 2 500 000 000 avril {YEAR}",
                    f"2 Fourniture de materiel informatique pour les lycees 75 000 000 juin {YEAR}"])
    rows, engine = plans.read_file("ppm.pdf", pdf, YEAR)
    assert engine == "pdf" and len(rows) == 2 and rows[0].amount == 2_500_000_000


def test_import_match_alert_and_link(monkeypatch):
    with SessionLocal() as db:
        c = Company(name="Solaire Sahel", country="SN", currency="XOF", sectors=["energie"], keywords=["solaire"],
                    target_countries=["SN"], notify_email="ppm@solaire-sahel.com")
        db.add(c)
        db.add(billing.start_trial(c, 14, "pro"))
        db.commit()
        rows, _ = plans.read_file("ppm.csv", CSV, YEAR)
        added, skipped = plans.import_rows(db, rows, "SN", "PPM Énergie")
        assert added == 3
        assert plans.import_rows(db, rows, "SN", "PPM Énergie") == (0, 3)  # pas de doublon
        assert plans.match_plans(db) >= 1
        pm = db.scalar(select(PlanMatch).where(PlanMatch.company_id == c.id))
        assert "solaires" in pm.plan.title
        sent = []
        monkeypatch.setattr("app.notify.send_plan_alert", lambda company, matches: sent.append(len(matches)))
        assert pipeline.send_plan_alerts(db) >= 1
        assert pipeline.send_plan_alerts(db) == 0
        t = Tender(fingerprint="ppm-avis", source_id="sn", country="SN", zone="UEMOA",
                   title="Avis d'appel d'offres : fourniture et installation de mini-centrales solaires rurales")
        db.add(t)
        db.commit()
        assert plans.link_tenders(db, [t]) == 1
        assert db.scalar(select(PlannedProcurement.tender_id).where(PlannedProcurement.id == pm.plan_id)) == t.id


def test_pages_and_access():
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"company_name": "PPM Admin", "country": "SN", "email": "admin@ppm-test.com",
                                         "password": PW, "accept_terms": True})
        with SessionLocal() as db:
            db.scalar(select(User).where(User.email == "admin@ppm-test.com")).is_admin = True
            db.commit()
        token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/connexion").text).group(1)
        c.post("/connexion", data={"email": "admin@ppm-test.com", "password": PW, "csrf_token": token})
        token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/admin/plans").text).group(1)
        r = c.post("/admin/plans", data={"csrf_token": token, "country": "CI", "year": str(YEAR)},
                   files={"file": ("ppm-ci.csv", CSV.replace(b"FCFA", b"XOF"), "text/csv")}, follow_redirects=False)
        assert "ajoutes=3" in r.headers["location"]
        r = c.post("/admin/plans", data={"csrf_token": token, "country": "CI"},
                   files={"file": ("x.pdf", b"%PDF-casse", "application/pdf")}, follow_redirects=False)
        assert "erreur" in r.headers["location"] or "ajoutes=0" in r.headers["location"]
        assert c.get("/app/prevus").status_code == 200
    with TestClient(app) as other:
        other.post("/api/auth/signup", json={"company_name": "PPM Client", "country": "SN", "email": "client@ppm-test.com",
                                             "password": PW, "accept_terms": True})
        token = re.search(r'name="csrf_token" value="([^"]+)"', other.get("/connexion").text).group(1)
        other.post("/connexion", data={"email": "client@ppm-test.com", "password": PW, "csrf_token": token})
        assert other.get("/admin/plans").status_code == 404
