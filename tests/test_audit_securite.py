"""Non-régression de l'audit de sécurité du 13/12/2026 (docs/AUDIT_SECURITE.md) : un test par correction."""
import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import billing, branding, notify
from app.config import get_settings
from app.db import SessionLocal
from app.main import app, can_contact, safe_website, stripe_event_matches
from app.models import Brand, BrandDomain, Company, Payment, Tender, User

PW = "Kedjenou-Attieke-2027"


def csrf(c, path="/connexion"):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(path).text).group(1)


def signup(c, email, company="Audit SARL", country="CI"):
    r = c.post("/api/auth/signup", json={"company_name": company, "country": country, "email": email, "password": PW,
                                          "accept_terms": True})
    assert r.status_code == 200, r.text
    return r.json()


def login(c, email):
    c.cookies.clear()
    r = c.post("/connexion", data={"email": email, "password": PW, "csrf_token": csrf(c)}, follow_redirects=False)
    assert r.status_code == 303


def user(email) -> User:
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email))
        db.expunge(u)
        return u


# --- 1. Aucun droit d'administration par l'inscription ------------------------------------------
def test_signup_never_grants_admin(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_email", "operateur@audit-ops.com")
    with TestClient(app) as c:
        signup(c, "operateur@audit-ops.com", "Usurpateur SARL")
    assert user("operateur@audit-ops.com").is_admin is False


# --- 2. E-mails : destinataire unique, TLS vérifié -------------------------------------------------
@pytest.mark.parametrize("bad", ["a@x.com, b@y.com", "a@x.com;b@y.com", "a@x.com\r\nBcc: b@y.com", "pas-une-adresse",
                                 "Nom <a@x.com>", "a@x.com b@y.com"])
def test_single_address_rejects_lists_and_headers(bad):
    assert notify.single_address(bad) == ""


def test_smtp_certificate_is_verified(monkeypatch):
    seen = {}

    class FakeSMTP:
        def __init__(self, *a, **k): ...
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, context=None): seen["context"] = context
        def login(self, *a): ...
        def send_message(self, msg): seen["to"], seen["subject"] = msg["To"], msg["Subject"]

    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.exemple.com")
    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    assert notify.send_email("client@exemple.com", "Objet\r\nBcc: x@y.com", "<p>x</p>")
    import ssl

    assert isinstance(seen["context"], ssl.SSLContext) and seen["context"].verify_mode == ssl.CERT_REQUIRED
    assert "\n" not in seen["subject"] and seen["to"] == "client@exemple.com"
    assert notify.send_email("a@x.com, b@y.com", "x", "<p>x</p>") is False


# --- 3. Canaux d'alerte contrôlés ------------------------------------------------------------------
def test_alert_channels_are_validated_and_whatsapp_is_unique():
    with TestClient(app) as c:
        signup(c, "canaux1@audit.ci", "Canaux Un")
        signup(c, "canaux2@audit.ci", "Canaux Deux")
        login(c, "canaux1@audit.ci")
        tok = csrf(c, "/app/profil")
        base = {"csrf_token": tok, "sectors": ["informatique"], "target_countries": ["CI"]}

        def save(**kw):
            return c.post("/app/profil", data=base | kw, follow_redirects=False).headers["location"]

        assert "error=notify_email" in save(notify_email="a@x.com, b@y.com")
        assert "error=notify_telegram" in save(notify_telegram_chat="https://evil")
        assert "saved=1" in save(notify_email="alertes@audit.ci", notify_whatsapp="+225 07 07 07 07 07",
                                 website="javascript:alert(1)")
        with SessionLocal() as db:
            co = db.get(Company, user("canaux1@audit.ci").company_id)
            assert co.notify_whatsapp == "+2250707070707" and co.website == ""
        # le même numéro ne peut pas être relié à une deuxième entreprise
        login(c, "canaux2@audit.ci")
        tok = csrf(c, "/app/profil")
        r = c.post("/app/profil", data={"csrf_token": tok, "notify_whatsapp": "+2250707070707"}, follow_redirects=False)
        assert "error=notify_whatsapp" in r.headers["location"]
        # API mobile : mêmes règles
        bearer = c.post("/api/auth/login", json={"email": "canaux2@audit.ci", "password": PW}).json()["token"]
        h = {"authorization": f"Bearer {bearer}"}
        assert c.put("/api/profile", json={"notify_email": "a@x.com;b@y.com"}, headers=h).status_code == 400
        assert c.put("/api/profile", json={"website": "javascript:alert(1)", "partnership_offer": "x" * 5000},
                     headers=h).status_code == 200
        me = c.get("/api/me", headers=h).json()["company"]
        assert me["website"] == "" and len(me["partnership_offer"]) == 2000


def test_whatsapp_number_shared_by_two_companies_is_not_guessed():
    from app.whatsapp_bot import company_for

    with SessionLocal() as db:
        for name in ("Doublon A", "Doublon B"):
            c = Company(name=name, country="CI", notify_email="")
            db.add(c)
            c.notify_whatsapp = "+2250101010199"
        db.commit()
        assert company_for(db, "2250101010199") is None


def test_safe_website_only_https():
    assert safe_website("https://exemple.ci") == "https://exemple.ci"
    for bad in ("http://exemple.ci", "javascript:alert(1)", "data:text/html,x", "https://a\"onmouseover=x"):
        assert safe_website(bad) == ""


# --- 4. Mise en relation : cloisonnement des marques -------------------------------------------------
def test_partner_request_respects_brand_scope():
    with SessionLocal() as db:
        closed = Brand(slug="audit-fermee", name="Marque fermée",
                       config={"features": {"partners": True, "partner_scope": "brand"}})
        db.add(closed)
        db.flush()
        inside = Company(name="Dans la marque", country="CI", notify_email="", brand_id=closed.id,
                         open_to_partnership=True, sectors=["informatique"])
        outside = Company(name="Hors marque", country="SN", notify_email="", open_to_partnership=True,
                          sectors=["informatique"])
        db.add_all([inside, outside])
        db.commit()
        assert can_contact(db, outside, inside) is False and can_contact(db, inside, outside) is False


def test_partner_request_requires_a_matched_tender():
    with TestClient(app) as c:
        signup(c, "demandeur@audit.ci", "Demandeur")
        with SessionLocal() as db:
            me = db.get(Company, user("demandeur@audit.ci").company_id)
            me.subscription.plan = "pro"
            other = Company(name="Cible", country="CI", notify_email="", open_to_partnership=True)
            t = Tender(fingerprint="audit-partenaire", source_id="x", country="CI", zone="UEMOA", title="AO non suivi")
            db.add_all([other, t])
            db.commit()
            ids = other.id, t.id
        bearer = c.post("/api/auth/login", json={"email": "demandeur@audit.ci", "password": PW}).json()["token"]
        r = c.post("/api/partners/request", json={"to_company_id": ids[0], "tender_id": ids[1]},
                   headers={"authorization": f"Bearer {bearer}"})
        assert r.status_code == 404


def test_partner_accepted_email_escapes_company_name(monkeypatch):
    sent = {}
    monkeypatch.setattr(notify, "send_email", lambda to, subject, html, *a, **k: sent.update(html=html) or True)
    with SessionLocal() as db:
        requester = Company(name="Demandeur", country="CI", notify_email="d@audit.ci")
        accepter = Company(name='<a href="https://hameconnage.example">Payez ici</a>', country="CI", notify_email="")
        db.add_all([requester, accepter])
        db.commit()
        notify.send_partner_accepted(requester, accepter, 7)
    assert "<a href=\"https://hameconnage" not in sent["html"] and "&lt;a href=" in sent["html"]
    assert "/app/groupements/7" in sent["html"] and "://" in sent["html"]


# --- 5. Marque blanche : équipe et expéditeur --------------------------------------------------------
def test_brand_admin_cannot_take_users_or_spoof_sender():
    with TestClient(app) as c:
        with SessionLocal() as db:
            a = Brand(slug="audit-a", name="Marque A", config={})
            b = Brand(slug="audit-b", name="Marque B", config={})
            db.add_all([a, b])
            db.commit()
            brand_a, brand_b = a.id, b.id
        signup(c, "chef-a@audit.ci", "Chef A")
        signup(c, "chef-b@audit.ci", "Chef B")
        signup(c, "client-b@audit.ci", "Client B")
        with SessionLocal() as db:
            for email, bid, admin_of in (("chef-a@audit.ci", brand_a, brand_a), ("chef-b@audit.ci", brand_b, brand_b),
                                         ("client-b@audit.ci", brand_b, None)):
                u = db.scalar(select(User).where(User.email == email))
                u.company.brand_id, u.brand_admin_id = bid, admin_of
            db.commit()
        login(c, "chef-a@audit.ci")
        tok = csrf(c, "/admin/marques/audit-a?tab=equipe")
        for target in ("client-b@audit.ci", "chef-b@audit.ci"):
            r = c.post("/admin/marques/audit-a/equipe", data={"csrf_token": tok, "email": target}, follow_redirects=False)
            assert "err=admin" in r.headers["location"]
        assert user("chef-b@audit.ci").brand_admin_id == brand_b and user("client-b@audit.ci").brand_admin_id is None
        # expéditeur : refusé hors des domaines vérifiés de la marque, accepté sur un domaine vérifié
        tok = csrf(c, "/admin/marques/audit-a?tab=emails")
        r = c.post("/admin/marques/audit-a/section/emails", data={"csrf_token": tok, "from_address": "pdg@banque.example"})
        assert "from_address" in r.text
        with SessionLocal() as db:
            assert branding.load_config(db.get(Brand, brand_a)).email.from_address == ""
            db.add(BrandDomain(brand_id=brand_a, domain="veille-a.example", token="t", verified_at=datetime.now(UTC)))
            db.commit()
        r = c.post("/admin/marques/audit-a/section/emails", data={"csrf_token": tok, "from_address": "alertes@veille-a.example"},
                   follow_redirects=False)
        assert r.status_code == 303
        with SessionLocal() as db:
            assert branding.load_config(db.get(Brand, brand_a)).email.from_address == "alertes@veille-a.example"


def test_store_links_must_be_https():
    with pytest.raises(ValueError):
        branding.BrandConfig.model_validate({"mobile": {"ios_url": "javascript:alert(1)"}})
    assert branding.BrandConfig.model_validate({"mobile": {"ios_url": "https://apps.apple.com/app/x"}})


# --- 6. Paiements Stripe -----------------------------------------------------------------------------
def test_stripe_event_must_match_account_amount_and_currency():
    with SessionLocal() as db:
        own = Brand(slug="audit-stripe", name="Stripe propre",
                    config={"payments": {"mode": "own_stripe", "stripe_secret_enc": "x", "stripe_webhook_secret_enc": "y"}})
        other = Brand(slug="audit-autre", name="Autre", config={})
        db.add_all([own, other])
        co = Company(name="Payeur", country="FR", notify_email="")
        db.add(co)
        db.flush()
        platform_pay = Payment(company_id=co.id, transaction_id="OPP-AUDIT-1", plan="pro", amount=55, currency="EUR",
                               provider="stripe")
        brand_pay = Payment(company_id=co.id, transaction_id="OPP-AUDIT-2", plan="pro", amount=55, currency="EUR",
                            provider="stripe", brand_id=own.id)
        db.add_all([platform_pay, brand_pay])
        db.commit()
        ok = {"amount_total": billing.stripe_amount(55, "EUR"), "currency": "eur"}
        assert stripe_event_matches(db, platform_pay, ok, None)
        assert not stripe_event_matches(db, platform_pay, ok, other)        # secret d'une autre marque
        assert not stripe_event_matches(db, platform_pay, {**ok, "amount_total": 100}, None)  # mauvais montant
        assert not stripe_event_matches(db, platform_pay, {**ok, "currency": "usd"}, None)
        assert stripe_event_matches(db, brand_pay, ok, own)
        assert not stripe_event_matches(db, brand_pay, ok, None)            # pas par le compte de la plateforme
        assert not stripe_event_matches(db, brand_pay, ok, other)


# --- 7. Déconnexion : la session copiée ne sert plus -------------------------------------------------
def test_logout_revokes_the_session_server_side():
    with TestClient(app) as c:
        signup(c, "sortie@audit.ci", "Sortie SARL")
        login(c, "sortie@audit.ci")
        stolen = dict(c.cookies)
        assert c.get("/app", follow_redirects=False).status_code == 200
        c.post("/deconnexion", data={"csrf_token": csrf(c, "/app")}, follow_redirects=False)
        c.cookies.clear()
        for k, v in stolen.items():
            c.cookies.set(k, v)
        assert c.get("/app", follow_redirects=False).status_code == 303  # renvoyé vers la connexion
        login(c, "sortie@audit.ci")  # une nouvelle connexion fonctionne
        assert c.get("/app", follow_redirects=False).status_code == 200


# --- 8. Divers ----------------------------------------------------------------------------------------
def test_ocr_render_size_is_capped():
    from app.gonogo import MAX_OCR_SIDE, ocr_scale

    for w, h in ((595, 842), (14400, 14400), (1, 500000)):
        assert max(w, h) * ocr_scale(w, h) <= MAX_OCR_SIDE + 1e-6
    assert ocr_scale(595, 842) == 2.0


def test_word_export_strips_control_characters():
    from app.drafting import to_docx

    assert to_docx("## Titre\nTexte\x00 avec\x0b des caractères\x1f collés d'un PDF").startswith(b"PK")


def test_collected_links_are_http_only():
    from app.main import templates

    http_url = templates.env.filters["http_url"]
    assert http_url("https://marches.example/avis") == "https://marches.example/avis"
    assert http_url("javascript:alert(1)") == "" and http_url("data:text/html,x") == ""


def test_csrf_cookie_uses_host_prefix_in_https(monkeypatch):
    from app.security import csrf_cookie_name

    monkeypatch.setattr(get_settings(), "base_url", "https://opportora.com")
    assert csrf_cookie_name() == "__Host-opp_csrf"
