"""Abonnements mensuels par entreprise, avec le moyen de paiement adapté à chaque pays africain.

- CinetPay : Mobile Money + carte en zone franc CFA, Guinée et RD Congo (XOF, XAF, GNF, CDF)
- Paystack : Nigeria, Ghana, Kenya, Afrique du Sud, Côte d'Ivoire (NGN, GHS, KES, ZAR, XOF)
- Stripe   : carte bancaire en USD (ou en EUR pour la zone euro) pour tous les autres pays, Afrique et monde
Sans clés configurées, un mode démo simule le paiement (pratique en développement).
"""
from __future__ import annotations

import hashlib
import hmac
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

from .config import get_settings
from .countries import currency_of
from .fx import convert
from .models import Company, Payment, Subscription


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    price_fcfa: int
    price_usd: int
    price_eur: int
    max_countries: int | None
    channels: tuple[str, ...]
    users: int
    features: tuple[str, ...]
    features_en: tuple[str, ...]


PLANS = {
    "essentiel": Plan("essentiel", "Essentiel", 15_000, 25, 23, 1, ("email",), 1,
                      ("1 pays surveillé", "Alertes quotidiennes par e-mail", "Résumé + check-list des pièces"),
                      ("1 country monitored", "Daily e-mail alerts", "Summary + document checklist")),
    "pro": Plan("pro", "Pro", 35_000, 59, 55, 5, ("email", "whatsapp", "telegram"), 3,
                ("Jusqu'à 5 pays", "Alertes e-mail + WhatsApp", "Analyse approfondie du DAO", "Bailleurs internationaux",
                 "Mise en relation avec des partenaires", "3 utilisateurs"),
                ("Up to 5 countries", "E-mail + WhatsApp alerts", "In-depth tender document analysis", "International donors",
                 "Partner matchmaking", "3 users")),
    "entreprise": Plan("entreprise", "Entreprise", 80_000, 135, 125, None, ("email", "whatsapp", "telegram"), 10,
                       ("Les 54 pays d'Afrique", "Banque mondiale, BAD, ONU, communautés régionales", "Marchés internationaux hors d'Afrique",
                        "Mise en relation avec des partenaires", "10 utilisateurs", "Accompagnement au montage des offres"),
                       ("All 54 African countries", "World Bank, AfDB, UN, regional bodies", "International tenders outside Africa",
                        "Partner matchmaking", "10 users", "Bid preparation support")),
}

CINETPAY = {"XOF", "XAF", "GNF", "CDF"}
PAYSTACK = {"NG": "NGN", "GH": "GHS", "KE": "KES", "ZA": "ZAR", "CI": "XOF"}


def provider_for(country: str, bv=None) -> str:
    s = get_settings()
    if _brand_stripe_key(bv):
        return "stripe"  # la marque encaisse sur son propre compte Stripe
    cur = currency_of(country)
    if country in PAYSTACK and s.paystack_secret_key and (country != "CI" or not s.cinetpay_api_key):
        return "paystack"
    if cur in CINETPAY and s.cinetpay_api_key:
        return "cinetpay"
    if s.stripe_secret_key:
        return "stripe"
    return "demo"


def price_for(plan: Plan, country: str, bv=None) -> tuple[int, str]:
    """Prix mensuel et monnaie facturée pour une entreprise de ce pays (tarifs propres à la marque inclus)."""
    o = _override(plan, bv)
    if o:
        from dataclasses import replace

        plan = replace(plan, price_fcfa=o.price_fcfa if o.price_fcfa is not None else plan.price_fcfa,
                       price_usd=o.price_usd if o.price_usd is not None else plan.price_usd,
                       price_eur=o.price_eur if o.price_eur is not None else plan.price_eur)
    cur = currency_of(country)
    provider = provider_for(country, bv)
    if provider == "stripe" and _brand_stripe_key(bv):
        if cur == "EUR":
            return plan.price_eur, "EUR"
        if cur in ("XOF", "XAF"):
            return plan.price_fcfa, cur  # Stripe accepte le franc CFA (XOF, XAF)
        return plan.price_usd, "USD"
    if cur in ("XOF", "XAF"):
        return plan.price_fcfa, cur
    if cur == "EUR":  # partenaires européens : facturés en euros (Stripe)
        return plan.price_eur, "EUR"
    if provider == "paystack" or (provider == "cinetpay" and cur in CINETPAY):
        local = convert(plan.price_usd, "USD", cur)
        step = 1000 if local and local > 50_000 else 10
        return int(round((local or plan.price_usd) / step) * step), cur
    return plan.price_usd, "USD"


def start_trial(company: Company, days: int | None = None, plan: str = "pro") -> Subscription:
    end = datetime.now(UTC) + timedelta(days=get_settings().trial_days if days is None else days)
    return Subscription(company=company, plan=plan if plan in PLANS else "pro", status="trial", current_period_end=end)


# Monnaies sans subdivision chez Stripe : le montant est transmis tel quel (pas de × 100)
STRIPE_ZERO_DECIMAL = {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND", "VUV",
                       "XAF", "XOF", "XPF"}


# Version de l'API Stripe fixée : un changement de version du compte ne modifie pas le comportement de l'intégration
STRIPE_API_VERSION = "2026-11-18.endive"
# Étiquette des sessions de paiement dans le tableau de bord Stripe (nom + 8 lettres, recommandation Stripe)
STRIPE_INTEGRATION_ID = "opportora-abonnement-kqwzvmtb"


def stripe_client(api_key: str):
    """Client Stripe officiel (StripeClient), asynchrone, version d'API fixée, nouvelles tentatives sûres."""
    import stripe

    return stripe.StripeClient(api_key, stripe_version=STRIPE_API_VERSION, http_client=stripe.HTTPXClient(),
                               max_network_retries=2)


def stripe_amount(amount: int, currency: str) -> int:
    return amount if currency.upper() in STRIPE_ZERO_DECIMAL else amount * 100


# ------------------------------------------------------------------------- marque blanche ---
def _override(plan: Plan, bv):
    return bv.cfg.pricing.plans.get(plan.code) if bv is not None else None


def plans_for(bv=None) -> list[Plan]:
    """Formules proposées par une marque (toutes par défaut)."""
    out = [p for p in PLANS.values() if not (_override(p, bv) and not _override(p, bv).enabled)]
    return out or list(PLANS.values())


def resolved_plans(bv=None, lang: str = "fr") -> list[Plan]:
    """Formules de la marque avec leurs noms et prix propres, prêtes à afficher."""
    from dataclasses import replace

    out = []
    for p in plans_for(bv):
        o = _override(p, bv)
        if o:
            p = replace(p, name=plan_name(p, bv, lang),
                        price_fcfa=o.price_fcfa if o.price_fcfa is not None else p.price_fcfa,
                        price_usd=o.price_usd if o.price_usd is not None else p.price_usd,
                        price_eur=o.price_eur if o.price_eur is not None else p.price_eur)
        out.append(p)
    return out


def plan_name(plan: Plan, bv=None, lang: str = "fr") -> str:
    o = _override(plan, bv)
    return (o.name.get(lang) if o else "") or plan.name


def _brand_stripe_key(bv) -> str:
    from .security import decrypt

    if bv is None or bv.cfg.payments.mode != "own_stripe" or not bv.cfg.payments.stripe_secret_enc:
        return ""
    return decrypt(bv.cfg.payments.stripe_secret_enc)


def is_active(company: Company) -> bool:
    sub = company.subscription
    if not sub or sub.status == "cancelled":
        return False
    end = sub.current_period_end
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    return end > datetime.now(UTC)


def activate(sub: Subscription, plan: str, months: int = 1) -> None:
    now = datetime.now(UTC)
    end = sub.current_period_end.replace(tzinfo=UTC) if sub.current_period_end else now
    sub.plan, sub.status = plan, "active"
    sub.current_period_end = max(end, now) + timedelta(days=30 * months)


async def create_checkout(company: Company, plan_code: str, email: str, bv=None) -> tuple[Payment, str]:
    """Crée le paiement chez le bon prestataire et renvoie l'URL de la page de paiement."""
    s = get_settings()
    plan = PLANS[plan_code]
    if plan not in plans_for(bv):
        raise ValueError("Formule non proposée")
    amount, currency = price_for(plan, company.country, bv)
    provider = provider_for(company.country, bv)
    brand_key = _brand_stripe_key(bv)
    payment = Payment(company_id=company.id, transaction_id=f"OPP-{uuid.uuid4().hex[:16].upper()}",
                      plan=plan.code, amount=amount, currency=currency, provider=provider,
                      brand_id=bv.id if bv is not None else None,
                      commission_pct=bv.cfg.payments.commission_pct if bv is not None and not bv.is_default else 0.0)
    brand_name = bv.name if bv is not None else s.app_name
    base = bv.base_url if bv is not None else s.base_url
    label = f"{brand_name} {plan_name(plan, bv)} — 1 mois"
    back = f"{base}/app/abonnement"
    async with httpx.AsyncClient(timeout=30) as client:
        if provider == "cinetpay":
            r = await client.post("https://api-checkout.cinetpay.com/v2/payment", json={
                "apikey": s.cinetpay_api_key, "site_id": s.cinetpay_site_id, "transaction_id": payment.transaction_id,
                "amount": amount, "currency": currency, "description": label, "channels": "ALL",
                "notify_url": f"{s.base_url}/api/billing/cinetpay/notify", "return_url": back,
                "metadata": str(company.id)})
            r.raise_for_status()
            data = r.json()
            if data.get("code") != "201":
                raise RuntimeError(f"CinetPay : {data.get('message')}")
            return payment, data["data"]["payment_url"]
        if provider == "paystack":
            r = await client.post("https://api.paystack.co/transaction/initialize",
                                  headers={"Authorization": f"Bearer {s.paystack_secret_key}"},
                                  json={"email": email, "amount": amount * 100, "currency": currency,
                                        "reference": payment.transaction_id, "callback_url": back,
                                        "metadata": {"company_id": company.id, "plan": plan.code}})
            r.raise_for_status()
            return payment, r.json()["data"]["authorization_url"]
        if provider == "stripe":
            # Checkout Sessions, sans payment_method_types : Stripe propose les moyens de paiement adaptés au client
            # (carte, prélèvement SEPA, portefeuilles…). La clé d'idempotence évite un double paiement en cas de
            # nouvelle tentative réseau.
            session = await stripe_client(brand_key or s.stripe_secret_key).v1.checkout.sessions.create_async(params={
                "mode": "payment", "success_url": back, "cancel_url": back, "client_reference_id": payment.transaction_id,
                "customer_email": email, "integration_identifier": STRIPE_INTEGRATION_ID,
                "line_items": [{"quantity": 1, "price_data": {
                    "currency": currency.lower(), "unit_amount": stripe_amount(amount, currency),
                    "product_data": {"name": label}}}],
                "metadata": {"transaction_id": payment.transaction_id}},
                options={"idempotency_key": f"checkout-{payment.transaction_id}"})
            return payment, session.url
    return payment, f"{back}?demo_paiement={payment.transaction_id}"


# --------------------------------------------------------------- vérifications

async def cinetpay_status(transaction_id: str) -> str:
    s = get_settings()
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post("https://api-checkout.cinetpay.com/v2/payment/check", json={
            "apikey": s.cinetpay_api_key, "site_id": s.cinetpay_site_id, "transaction_id": transaction_id})
        r.raise_for_status()
        return (r.json().get("data") or {}).get("status", "UNKNOWN")  # ACCEPTED | REFUSED | ...


async def paystack_status(reference: str) -> str:
    s = get_settings()
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(f"https://api.paystack.co/transaction/verify/{reference}",
                             headers={"Authorization": f"Bearer {s.paystack_secret_key}"})
        r.raise_for_status()
        return (r.json().get("data") or {}).get("status", "unknown")  # success | failed | abandoned


def verify_paystack_signature(body: bytes, signature: str) -> bool:
    secret = get_settings().paystack_secret_key.encode()
    return bool(secret) and hmac.compare_digest(hmac.new(secret, body, hashlib.sha512).hexdigest(), signature or "")


def verify_stripe_signature(body: bytes, header: str, tolerance: int = 300, secret: str | None = None) -> bool:
    """Signature Stripe vérifiée par le SDK officiel : horodatage borné, et toutes les signatures v1 acceptées
    (pendant le renouvellement d'un secret, Stripe en envoie deux)."""
    import stripe

    secret = get_settings().stripe_webhook_secret if secret is None else secret
    if not secret or not header:
        return False
    try:
        return stripe.WebhookSignature.verify_header(body.decode("utf-8"), header, secret, tolerance)
    except (stripe.SignatureVerificationError, UnicodeDecodeError, ValueError):
        return False


def verify_cinetpay_token(form: dict, token: str) -> bool:
    """En-tête x-token (HMAC SHA256) de CinetPay. Le paiement est de toute façon revérifié par l'API."""
    s = get_settings()
    if not s.cinetpay_secret_key:
        return False
    keys = ["cpm_site_id", "cpm_trans_id", "cpm_trans_date", "cpm_amount", "cpm_currency", "signature",
            "payment_method", "cel_phone_num", "cpm_phone_prefixe", "cpm_language", "cpm_version",
            "cpm_payment_config", "cpm_page_action", "cpm_custom", "cpm_designation", "cpm_error_message"]
    data = "".join(str(form.get(k, "")) for k in keys)
    expected = hmac.new(s.cinetpay_secret_key.encode(), data.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, token or "")
