"""Marque blanche : thème, domaines, images, cloisonnement des administrateurs, tarifs, paiements, aperçu."""
import io
import json
import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app import billing, branding
from app.db import SessionLocal
from app.main import app
from app.models import Brand, BrandDomain, Company, Match, Payment, Tender, User

PW = "Thieboudienne-2027!"


def csrf(c, path):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).text).group(1)


def signup(c, email, company, country="SN", host=None):
    headers = {"host": host} if host else {}
    r = c.post("/api/auth/signup", json={"company_name": company, "country": country, "email": email, "password": PW,
                                          "accept_terms": True}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def login(c, email, host="testserver"):
    c.cookies.clear()
    token = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/connexion", headers={"host": host}).text).group(1)
    r = c.post("/connexion", data={"email": email, "password": PW, "csrf_token": token}, headers={"host": host},
               follow_redirects=False)
    assert r.status_code == 303, r.text


def make_admin(email):
    with SessionLocal() as db:
        db.scalar(select(User).where(User.email == email)).is_admin = True
        db.commit()


class FakeAnswer:
    def __init__(self, value):
        self.strings = [value.encode()]


class FakeResolver:
    records: dict = {}

    def resolve(self, name, kind, lifetime=None):
        if name not in self.records:
            raise LookupError(name)
        return [FakeAnswer(self.records[name])]


@pytest.fixture
def admin_client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            exists = db.scalar(select(User).where(User.email == "plateforme@opportora-ops.com"))
        if not exists:
            signup(c, "plateforme@opportora-ops.com", "Opérateur Plateforme")
        make_admin("plateforme@opportora-ops.com")
        login(c, "plateforme@opportora-ops.com")
        yield c


def png(w=300, h=100, color=(15, 110, 92)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def test_config_validation_and_contrast():
    cfg = branding.BrandConfig()
    assert branding.theme_warnings(cfg.theme) == []  # la charte par défaut est lisible
    with pytest.raises(ValueError):
        branding.BrandConfig.model_validate({"theme": {"primary": "red"}})
    with pytest.raises(ValueError):
        branding.BrandConfig.model_validate({"content": {"website": "javascript:alert(1)"}})
    pale = branding.Theme(primary="#F5F5F5")
    assert any("action" in w.lower() or "bouton" in w.lower() for w in branding.theme_warnings(pale))
    assert branding.readable_on("#14213D") == "#FFFFFF"
    assert branding.contrast("#000000", "#FFFFFF") == pytest.approx(21, rel=0.01)


def test_stripe_amount_zero_decimal_currencies():
    assert billing.stripe_amount(35_000, "XOF") == 35_000  # pas de × 100 pour le franc CFA
    assert billing.stripe_amount(59, "USD") == 5_900


def test_default_theme_brand_api_and_public_files():
    with TestClient(app) as c:
        css = c.get("/theme/opportora.css")
        assert css.status_code == 200 and "--primary:#0F6E5C" in css.text and "@font-face" in css.text
        assert "immutable" in css.headers["cache-control"]
        data = c.get("/api/brand").json()
        assert data["name"] == "Opportora" and "stripe" not in json.dumps(data).lower()
        assert c.get("/manifest.webmanifest").json()["theme_color"] == "#0F6E5C"
        assert "Sitemap:" in c.get("/robots.txt").text
        assert "<urlset" in c.get("/sitemap.xml").text
        assert c.get("/theme/inconnue.css").status_code == 404


def test_full_white_label_lifecycle(admin_client, monkeypatch):
    c = admin_client
    # Création d'une marque à partir des réglages d'origine
    r = c.post("/admin/marques", data={"name": "Sahel Marchés", "slug": "sahel", "csrf_token": csrf(c, "/admin/marques")},
               follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/marques/sahel"
    assert c.post("/admin/marques", data={"name": "X", "slug": "Mauvais Slug", "csrf_token": csrf(c, "/admin/marques")},
                  follow_redirects=False).headers["location"].endswith("error=slug")

    # Thème : couleur invalide refusée, couleur valide enregistrée et version incrémentée
    page = "/admin/marques/sahel?tab=theme"
    token = csrf(c, page)
    bad = c.post("/admin/marques/sahel/section/theme", data={"csrf_token": token, "primary": "vert"})
    assert bad.status_code == 200 and "notice error" in bad.text
    ok = c.post("/admin/marques/sahel/section/theme", data={
        "csrf_token": token, "ink": "#1B1B3A", "paper": "#FAF7F0", "surface": "#FFFFFF", "primary": "#7A1F2B",
        "accent": "#8A6D00", "danger": "#B42318", "font": "manrope", "heading_font": "same", "radius": "10",
        "density": "compact", "header_style": "ink", "logo_accent": "hel", "logo_height": "36"}, follow_redirects=False)
    assert ok.status_code == 303
    with SessionLocal() as db:
        brand = db.scalar(select(Brand).where(Brand.slug == "sahel"))
        assert brand.config["theme"]["primary"] == "#7A1F2B" and brand.version >= 2
    css = c.get("/theme/sahel.css").text
    assert "--primary:#7A1F2B" in css and "Manrope" in css and "--radius:10px" in css

    # Textes bilingues
    token = csrf(c, "/admin/marques/sahel?tab=contenus")
    c.post("/admin/marques/sahel/section/contenus", data={
        "csrf_token": token, "hero_title__fr": "Les marchés du Sahel, chaque matin.", "hero_title__en": "Sahel tenders, daily.",
        "tagline__fr": "Veille Sahel", "tagline__en": "Sahel watch", "support_email": "aide@sahel-marches.com"})

    # Images : PNG accepté et ré-encodé, SVG refusé
    token = csrf(c, "/admin/marques/sahel")
    r = c.post("/admin/marques/sahel/images/logo", data={"csrf_token": token},
               files={"file": ("logo.png", png(), "image/png")}, follow_redirects=False)
    assert "ok=1" in r.headers["location"]
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    r = c.post("/admin/marques/sahel/images/favicon", data={"csrf_token": token},
               files={"file": ("x.svg", svg, "image/svg+xml")}, follow_redirects=False)
    assert "err=image" in r.headers["location"]
    img = c.get("/marque/sahel/logo")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert img.headers["x-content-type-options"] == "nosniff"

    # Domaine personnalisé : non vérifié, puis vérifié par l'enregistrement TXT
    token = csrf(c, "/admin/marques/sahel?tab=domaines")
    c.post("/admin/marques/sahel/domaines", data={"csrf_token": token, "domain": "appels.sahel-marches.com"})
    assert "err=domain" in c.post("/admin/marques/sahel/domaines", data={"csrf_token": token, "domain": "pas un domaine"},
                                   follow_redirects=False).headers["location"]
    with SessionLocal() as db:
        dom = db.scalar(select(BrandDomain).where(BrandDomain.domain == "appels.sahel-marches.com"))
        dom_id, value = dom.id, branding.txt_record_value(dom)
    assert c.get("/internal/tls-check?domain=appels.sahel-marches.com").status_code == 404
    host = {"host": "appels.sahel-marches.com"}
    assert "Sahel" not in c.get("/", headers=host).text.split("<title>")[1][:60]  # pas encore servie

    import dns.resolver

    FakeResolver.records = {"_opportora.appels.sahel-marches.com": value}
    monkeypatch.setattr(dns.resolver, "Resolver", FakeResolver)
    c.post(f"/admin/marques/sahel/domaines/{dom_id}/verifier", data={"csrf_token": token})
    assert c.get("/internal/tls-check?domain=appels.sahel-marches.com").text == "ok"
    assert c.get("/internal/tls-check?domain=inconnu.example.com").status_code == 404

    home = c.get("/", headers=host).text
    assert "Les marchés du Sahel, chaque matin." in home and "/theme/sahel.css" in home
    assert "Propulsé par" in home  # mention « propulsé par » active par défaut
    assert c.get("/api/brand", headers=host).json()["slug"] == "sahel"

    # Tarifs propres : Pro à 30 000 FCFA, Essentiel retiré
    token = csrf(c, "/admin/marques/sahel?tab=tarifs")
    c.post("/admin/marques/sahel/tarifs", data={"csrf_token": token, "pro__enabled": "on", "pro__fcfa": "30000",
                                                "pro__name_fr": "Sahel Pro", "entreprise__enabled": "on",
                                                "trial_days": "7", "trial_plan": "pro"})
    plans = c.get("/api/plans?country=SN", headers=host).json()
    assert [p["code"] for p in plans] == ["pro", "entreprise"] and plans[0]["amount"] == 30000

    # Couverture : seulement le Sénégal et le Mali
    token = csrf(c, "/admin/marques/sahel?tab=couverture")
    c.post("/admin/marques/sahel/couverture", data={"csrf_token": token, "allowed_countries": ["SN", "ML"],
                                                    "default_countries": ["SN", "CI"]})

    # Une PME s'inscrit sur le domaine de la marque : rattachement, essai et pays de la marque
    with TestClient(app) as client:
        signup(client, "pme@sahel-btp.com", "Sahel BTP", "SN", host="appels.sahel-marches.com")
    with SessionLocal() as db:
        company = db.scalar(select(Company).where(Company.name == "Sahel BTP"))
        assert company.brand.slug == "sahel" and company.target_countries == ["SN"]
        assert company.accepted_terms_at is not None
        sub = company.subscription
        end = sub.current_period_end.replace(tzinfo=sub.current_period_end.tzinfo or UTC)
        assert timedelta(days=6) < end - datetime.now(UTC) < timedelta(days=8)

    # Paiements : clé Stripe chiffrée, jamais réaffichée ni exportée
    token = csrf(c, "/admin/marques/sahel?tab=paiements")
    c.post("/admin/marques/sahel/paiements", data={"csrf_token": token, "mode": "own_stripe",
                                                    "stripe_secret": "sk_test_" + "a" * 24, "stripe_webhook_secret": "whsec_" + "b" * 24,
                                                    "commission_pct": "15"})
    pay_page = c.get("/admin/marques/sahel?tab=paiements").text
    assert "sk_test_" not in pay_page and "enregistrée" in pay_page
    with SessionLocal() as db:
        cfg = branding.load_config(db.scalar(select(Brand).where(Brand.slug == "sahel")))
        assert cfg.payments.mode == "own_stripe" and cfg.payments.commission_pct == 15
        assert cfg.payments.stripe_secret_enc and "sk_test" not in cfg.payments.stripe_secret_enc
    exported = c.get("/admin/marques/sahel/export.json").text
    assert "stripe_secret" not in exported and "Les marchés du Sahel" in exported

    # Webhook Stripe propre à la marque : signature vérifiée avec le secret de la marque
    assert c.post("/api/billing/stripe/webhook/sahel", content=b"{}", headers={"stripe-signature": "t=1,v1=00"}).status_code == 401
    assert c.post("/api/billing/stripe/webhook/inconnue", content=b"{}").status_code == 404

    # Import : la configuration est remplacée, les clés de paiement restent
    data = json.loads(exported)
    data["config"]["content"]["tagline"] = {"fr": "Importée", "en": "Imported"}
    token = csrf(c, "/admin/marques/sahel?tab=avance")
    c.post("/admin/marques/sahel/import", data={"csrf_token": token},
           files={"file": ("m.json", json.dumps(data).encode(), "application/json")})
    with SessionLocal() as db:
        cfg = branding.load_config(db.scalar(select(Brand).where(Brand.slug == "sahel")))
        assert cfg.content.tagline.fr == "Importée" and cfg.payments.stripe_secret_enc

    # Aperçu : réservé aux administrateurs
    assert "/theme/sahel.css" in c.get("/?apercu=sahel").text
    with TestClient(app) as anonymous:
        assert "/theme/sahel.css" not in anonymous.get("/?apercu=sahel").text


def test_brand_admin_is_confined_to_its_brand(admin_client):
    c = admin_client
    token = csrf(c, "/admin/marques")
    for slug in ("alpha", "beta"):
        c.post("/admin/marques", data={"name": slug.title(), "slug": slug, "csrf_token": token})
    with TestClient(app) as other:
        signup(other, "gerant@alpha-conseil.com", "Alpha Conseil")
    token = csrf(c, "/admin/marques/alpha?tab=equipe")
    c.post("/admin/marques/alpha/equipe", data={"csrf_token": token, "email": "gerant@alpha-conseil.com"})

    with TestClient(app) as b:
        login(b, "gerant@alpha-conseil.com")
        assert b.get("/admin/marques", follow_redirects=False).headers["location"] == "/admin/marques/alpha"
        assert b.get("/admin/marques/alpha").status_code == 200
        assert b.get("/admin/marques/beta").status_code == 404
        assert b.get("/admin").status_code == 404  # le reste de la console reste fermé
        assert b.get("/admin/entreprises").status_code == 404
        # Réglages réservés à la plateforme : ni commission, ni mention « propulsé par »
        page = b.get("/admin/marques/alpha?tab=fonctions").text
        assert 'name="powered_by"' not in page
        token = csrf(b, "/admin/marques/alpha?tab=fonctions")
        b.post("/admin/marques/alpha/section/fonctions", data={"csrf_token": token, "signup_open": "on", "powered_by": ""})
        token = csrf(b, "/admin/marques/alpha?tab=paiements")
        b.post("/admin/marques/alpha/paiements", data={"csrf_token": token, "mode": "platform", "commission_pct": "0"})
        assert b.post("/admin/marques", data={"name": "Pirate", "slug": "pirate", "csrf_token": token},
                      follow_redirects=False).headers["location"] == "/admin/marques"
    with SessionLocal() as db:
        cfg = branding.load_config(db.scalar(select(Brand).where(Brand.slug == "alpha")))
        assert cfg.features.powered_by is True and cfg.payments.commission_pct == 0
        assert db.scalar(select(Brand).where(Brand.slug == "pirate")) is None


def test_partner_directory_scoped_to_brand(admin_client):
    from app.main import partners_for

    c = admin_client
    c.post("/admin/marques", data={"name": "Gamma", "slug": "gamma", "csrf_token": csrf(c, "/admin/marques")})
    with SessionLocal() as db:
        gamma = db.scalar(select(Brand).where(Brand.slug == "gamma"))
        cfg = branding.load_config(gamma)
        cfg.features.partner_scope = "brand"
        gamma.config = cfg.model_dump(mode="json")
        default = branding.ensure_default_brand(db)
        a = Company(name="A", country="SN", currency="XOF", sectors=["btp"], brand_id=gamma.id)
        b = Company(name="B", country="SN", currency="XOF", sectors=["btp"], open_to_partnership=True, brand_id=default.id)
        d = Company(name="D", country="SN", currency="XOF", sectors=["btp"], open_to_partnership=True, brand_id=gamma.id)
        db.add_all([a, b, d])
        db.add(billing.start_trial(a, 14, "pro"))
        t = Tender(fingerprint="pf", source_id="x", country="SN", zone="UEMOA", title="Travaux", categories=["btp"])
        db.add(t)
        db.commit()
        assert [x.name for x in partners_for(db, a, t)] == ["D"]


def test_backfill_checklist_filters_reminders_and_logout(monkeypatch):
    from app import pipeline

    with SessionLocal() as db:
        db.add(Tender(fingerprint="bf1", source_id="t", country="SN", zone="UEMOA", title="Construction d'un forage à Thiès",
                      categories=["eau_environnement"], checklist=["Caution", "Attestation fiscale", "Références"],
                      deadline=datetime.now(UTC) + timedelta(days=2), international=True))
        db.commit()
    with TestClient(app) as c:
        signup(c, "eau@forages-sn.com", "Forages SN", "SN")
        with SessionLocal() as db:
            company = db.scalar(select(Company).where(Company.name == "Forages SN"))
            company.sectors, company.keywords = ["eau_environnement"], ["forage"]
            db.commit()
            assert pipeline.backfill_company(db, company) >= 1  # rattrapage des marchés encore ouverts
            assert pipeline.backfill_company(db, company) == 0  # sans doublon
            m = db.scalar(select(Match).join(Tender).where(Match.company_id == company.id, Tender.fingerprint == "bf1"))
            tid = m.tender_id
            assert isinstance(m.reasons[0], dict)  # raisons sous forme de codes, traduites à l'affichage
        login(c, "eau@forages-sn.com")
        dash = c.get("/app?vue=ouverts&tri=echeance").text
        assert "Construction d&#39;un forage" in dash and "J-2" in dash
        # Cocher une pièce du dossier (requête en arrière-plan)
        token = csrf(c, f"/app/ao/{tid}")
        r = c.post(f"/app/ao/{tid}/piece", data={"csrf_token": token, "item": "1", "done": "1"},
                   headers={"x-requested-with": "fetch"})
        assert r.json() == {"done": 1, "total": 3}
        with SessionLocal() as db:
            m = db.scalar(select(Match).where(Match.tender_id == tid, Match.company_id == company.id))
            assert m.checklist_done == [1] and m.status == "saved"
        # Rappel J-3 envoyé une seule fois
        calls = []
        monkeypatch.setattr("app.notify.deliver_deadline_reminder", lambda company, matches: calls.append(len(matches)))
        monkeypatch.setattr("app.notify.send_trial_reminder", lambda company, days: None)
        with SessionLocal() as db:
            assert pipeline.send_reminders(db)["deadline_reminders"] >= 1
            assert pipeline.send_reminders(db)["deadline_reminders"] == 0
        assert len(calls) >= 1
        # Déconnexion : uniquement en POST avec jeton CSRF
        assert c.get("/deconnexion", headers={"accept": "text/html"}).status_code == 405
        r = c.post("/deconnexion", data={"csrf_token": csrf(c, "/app")}, follow_redirects=False)
        assert r.status_code == 303


def test_error_pages_and_profile_error_codes():
    with TestClient(app) as c:
        r = c.get("/page-inexistante", headers={"accept": "text/html"})
        assert r.status_code == 404 and "Page introuvable" in r.text
        assert c.get("/page-inexistante").headers["content-type"].startswith("application/json")
        signup(c, "profil@test-sn.com", "Profil SN")
        login(c, "profil@test-sn.com")
        html = c.get("/app/profil?error=<script>alert(1)</script>").text
        assert "<script>alert(1)" not in html and "notice error" not in html


def test_signup_requires_terms_on_web():
    with TestClient(app) as c:
        token = csrf(c, "/inscription")
        r = c.post("/inscription", data={"csrf_token": token, "company_name": "Sans CGU", "country": "SN",
                                         "email": "cgu@test-sn.com", "password": PW})
        assert r.status_code == 400 and "conditions générales" in r.text
        r = c.post("/inscription", data={"csrf_token": token, "company_name": "Avec CGU", "country": "SN",
                                         "email": "cgu@test-sn.com", "password": PW, "accept_terms": "1"},
                   follow_redirects=False)
        assert r.status_code == 303


def test_payment_records_brand_and_commission(admin_client):
    import asyncio

    c = admin_client
    c.post("/admin/marques", data={"name": "Delta", "slug": "delta", "csrf_token": csrf(c, "/admin/marques")})
    with SessionLocal() as db:
        delta = db.scalar(select(Brand).where(Brand.slug == "delta"))
        cfg = branding.load_config(delta)
        cfg.payments.commission_pct = 20
        delta.config = cfg.model_dump(mode="json")
        company = Company(name="Delta Client", country="SN", currency="XOF", brand_id=delta.id)
        db.add(company)
        db.commit()
        bv = branding.view(delta, db)
        payment, url = asyncio.run(billing.create_checkout(company, "pro", "x@delta.com", bv))
        assert isinstance(payment, Payment) and payment.brand_id == delta.id and payment.commission_pct == 20
        assert payment.transaction_id.startswith("OPP-")


def test_memory_rate_limiter_purges_idle_keys():
    import time

    from app.security import RateLimiter

    r = RateLimiter()
    r._mem["ip-ancienne"].append(time.time() - 2 * RateLimiter.MAX_WINDOW)
    r._last_purge = 0
    r.hit("ip-recente", 5, 60)
    assert "ip-ancienne" not in r._mem and "ip-recente" in r._mem
