"""Intégration Stripe selon les bonnes pratiques : client officiel, version d'API fixée, idempotence,
moyens de paiement dynamiques, paiements différés (prélèvement SEPA) traités par webhook."""
import asyncio
import json
import time

import stripe
from fastapi.testclient import TestClient

from app import billing
from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import Company, Payment, Subscription

SECRET = "whsec_test_" + "s" * 24


def signed(event: dict, secret: str = SECRET) -> tuple[bytes, dict]:
    body = json.dumps(event).encode()
    ts = int(time.time())
    sig = stripe.WebhookSignature._compute_signature(f"{ts}.{body.decode()}", secret)
    return body, {"stripe-signature": f"t={ts},v1={sig}", "content-type": "application/json"}


def test_checkout_session_follows_stripe_best_practices(monkeypatch):
    seen = {}

    class Session:
        url = "https://checkout.stripe.com/c/pay/cs_test_1"

    class Sessions:
        async def create_async(self, params=None, options=None):
            seen["params"], seen["options"] = params, options
            return Session()

    class Client:
        def __init__(self, key):
            seen["key"] = key
            self.v1 = type("V1", (), {"checkout": type("C", (), {"sessions": Sessions()})()})()

    monkeypatch.setattr(billing, "stripe_client", Client)
    monkeypatch.setattr(get_settings(), "stripe_secret_key", "rk_test_" + "k" * 24)
    with SessionLocal() as db:
        company = Company(name="Lyon Achats SAS", country="FR", currency="EUR", notify_email="")
        db.add(company)
        db.commit()
        payment, url = asyncio.run(billing.create_checkout(company, "pro", "achats@lyon.example"))
    p = seen["params"]
    assert url == Session.url and payment.provider == "stripe" and payment.currency == "EUR"
    assert "payment_method_types" not in p  # moyens de paiement dynamiques (carte, SEPA, portefeuilles)
    assert p["client_reference_id"] == payment.transaction_id
    assert p["line_items"][0]["price_data"]["unit_amount"] == billing.stripe_amount(payment.amount, "EUR")
    assert p["integration_identifier"] == billing.STRIPE_INTEGRATION_ID
    assert seen["options"]["idempotency_key"] == f"checkout-{payment.transaction_id}"


def test_stripe_client_pins_the_api_version():
    client = billing.stripe_client("rk_test_" + "k" * 24)
    assert client._requestor._options.stripe_version == billing.STRIPE_API_VERSION


def test_delayed_payment_is_activated_only_when_funds_arrive(monkeypatch):
    monkeypatch.setattr(get_settings(), "stripe_webhook_secret", SECRET)
    with SessionLocal() as db:
        company = Company(name="Prélèvement SARL", country="FR", currency="EUR", notify_email="")
        db.add(company)
        db.flush()
        db.add(billing.start_trial(company, days=0))
        payment = Payment(company_id=company.id, transaction_id="OPP-SEPA-0001", plan="pro", amount=55, currency="EUR",
                          provider="stripe")
        failing = Payment(company_id=company.id, transaction_id="OPP-SEPA-0002", plan="pro", amount=55, currency="EUR",
                          provider="stripe")
        db.add_all([payment, failing])
        db.commit()
        cid = company.id
    session = {"client_reference_id": "OPP-SEPA-0001", "amount_total": 5500, "currency": "eur"}

    def send(kind, obj):
        body, headers = signed({"type": kind, "data": {"object": obj}})
        assert c.post("/api/billing/stripe/webhook", content=body, headers=headers).status_code == 200

    def state(tid):
        with SessionLocal() as db:
            p = db.query(Payment).filter_by(transaction_id=tid).one()
            sub = db.query(Subscription).filter_by(company_id=cid).one()
            return p.status, sub.status

    with TestClient(app) as c:
        send("checkout.session.completed", session | {"payment_status": "unpaid"})
        assert state("OPP-SEPA-0001")[0] == "pending"  # prélèvement en cours : pas encore d'accès
        send("checkout.session.async_payment_succeeded", session | {"payment_status": "paid"})
        assert state("OPP-SEPA-0001") == ("paid", "active")
        send("checkout.session.async_payment_succeeded", session | {"payment_status": "paid"})  # rejoué : sans effet
        assert state("OPP-SEPA-0001") == ("paid", "active")
        send("checkout.session.async_payment_failed", session | {"client_reference_id": "OPP-SEPA-0002",
                                                                   "payment_status": "unpaid"})
        assert state("OPP-SEPA-0002")[0] == "failed"
        # signature d'un autre secret : refusée
        body, headers = signed({"type": "checkout.session.completed", "data": {"object": session}}, "whsec_autre_" + "x" * 20)
        assert c.post("/api/billing/stripe/webhook", content=body, headers=headers).status_code == 401


def test_signature_accepts_any_of_several_v1_signatures(monkeypatch):
    """Pendant le renouvellement d'un secret de webhook, Stripe envoie deux signatures v1."""
    body = b'{"type": "ping"}'
    ts = int(time.time())
    good = stripe.WebhookSignature._compute_signature(f"{ts}.{body.decode()}", SECRET)
    header = f"t={ts},v1={'0' * 64},v1={good}"
    assert billing.verify_stripe_signature(body, header, secret=SECRET)
    assert not billing.verify_stripe_signature(body, f"t={ts - 3600},v1={good}", secret=SECRET)  # trop ancien
