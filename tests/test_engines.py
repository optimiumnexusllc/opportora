import asyncio
from pathlib import Path

import httpx

from app.engines.analyzers import RulesAnalyzer, classify, last_ai_message
from app.engines.base import Source, load_sources
from app.engines.collector_http import HttpCollector
from app.engines.textutils import extract_amount, extract_checklist, extract_deadline

FIX = Path(__file__).parent / "fixtures"
PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731 - résolution DNS simulée (adresse publique)
SRC = Source(id="test", name="Test", country="CI", zone="UEMOA", url="https://portail.test/avis")


def mock_client():
    def handler(request):
        path = request.url.path
        if path == "/avis":
            return httpx.Response(200, html=(FIX / "portail.html").read_text())
        if path == "/avis/101":
            return httpx.Response(200, html=(FIX / "avis101.html").read_text())
        return httpx.Response(200, html="<html><body><p>Travaux, dépôt avant le 05/02/2027.</p></body></html>")
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_textutils():
    txt = "Publié le 10/12/2026. Les offres seront déposées au plus tard le 20 janvier 2027. Budget : 46 000 000 FCFA"
    assert extract_deadline(txt).strftime("%d/%m/%Y") == "20/01/2027"
    assert extract_amount(txt) == 46_000_000
    assert extract_amount("montant de (46 000 000) CFA francs") == 46_000_000


def test_checklist_detects_pieces():
    items = extract_checklist((FIX / "avis101.html").read_text())
    joined = " ".join(items)
    for word in ("Caution", "RCCM", "fiscale", "CNPS", "Quittance", "BPU", "DQE", "Références"):
        assert word in joined, word


def test_http_collector_heuristics():
    items = asyncio.run(HttpCollector(client=mock_client(), resolve=PUBLIC).collect(SRC))
    assert len(items) == 2  # les liens « contact » et « actualités » sont ignorés
    info = items[0]
    assert info.url == "https://portail.test/avis/101"
    assert info.amount == 46_000_000
    assert info.deadline.strftime("%d/%m/%Y") == "20/01/2027"
    assert "013/AONO/MINSANTE/2027" in info.reference


def test_rules_analyzer():
    items = asyncio.run(HttpCollector(client=mock_client(), resolve=PUBLIC).collect(SRC))
    a = asyncio.run(RulesAnalyzer().analyze(items[0]))
    assert "informatique" in a.categories
    assert "20/01/2027" in a.summary
    assert len(a.checklist) >= 8
    assert classify("Travaux de réhabilitation de la route") == ["btp"]


def test_deerflow_state_parsing():
    state = {"messages": [{"type": "human", "content": "x"}, {"type": "ai", "content": [{"type": "text", "text": '{"summary": "ok"}'}]}]}
    assert last_ai_message(state) == '{"summary": "ok"}'


def test_sources_file():
    sources = load_sources(include_disabled=True)
    assert {s.zone for s in sources} >= {"UEMOA", "CEMAC", "EAC", "SADC", "INTERNATIONAL"}
    assert len({s.country for s in sources} - {"XX"}) == 54  # les 54 pays africains


def test_worldbank_collector_keeps_african_open_notices():
    from app.engines.collector_api import WorldBankCollector

    payload = {"procnotices": [
        {"id": "OP001", "project_ctry_name": "Kenya", "notice_type": "Invitation for Bids", "bid_description": "Supply of laboratory equipment",
         "noticedate": "10-Dec-2026", "submission_deadline_date": "2027-01-25T00:00:00Z", "project_name": "Health Systems"},
        {"id": "OP002", "project_ctry_name": "India", "notice_type": "Invitation for Bids", "bid_description": "Roads"},
        {"id": "OP003", "project_ctry_name": "Senegal", "notice_type": "Contract Award", "bid_description": "Award"},
        {"id": "OP004", "project_ctry_name": "Cote d'Ivoire", "notice_type": "Request for Expression of Interest", "bid_description": "Consultancy for audit"},
    ]}
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)))
    src = Source(id="worldbank-africa", name="WB", country="XX", url="https://search.worldbank.org/api/v2/procnotices", engine="worldbank")
    items = asyncio.run(WorldBankCollector(client=client).collect(src))
    assert [(i.country, i.zone) for i in items] == [("KE", "EAC"), ("CI", "UEMOA")]
    assert items[0].deadline.strftime("%Y-%m-%d") == "2027-01-25"
    assert items[0].url.endswith("/OP001")


def test_ocds_collector_follows_pages():
    from app.engines.collector_api import OCDSCollector

    page1 = {"releases": [{"ocid": "ocds-1", "date": "2026-12-11T08:00:00Z", "buyer": {"name": "Eskom"},
                           "tender": {"id": "T1", "title": "Supply of transformers", "status": "active",
                                      "value": {"amount": 1500000, "currency": "ZAR"},
                                      "tenderPeriod": {"endDate": "2027-01-15T11:00:00Z"},
                                      "documents": [{"url": "https://etenders/doc1.pdf"}]}}],
             "links": {"next": "https://ocds.test/page2"}}
    page2 = {"releases": [{"ocid": "ocds-2", "tender": {"title": "Old", "status": "complete"}}], "links": {}}

    def handler(request):
        return httpx.Response(200, json=page2 if "page2" in str(request.url) else page1)

    src = Source(id="za-etenders", name="eTenders", country="ZA", url="https://ocds.test/api", engine="ocds")
    items = asyncio.run(OCDSCollector(client=httpx.AsyncClient(transport=httpx.MockTransport(handler))).collect(src))
    assert len(items) == 1 and items[0].buyer == "Eskom" and items[0].zone == "SADC"
    assert items[0].amount == 1_500_000 and items[0].url.endswith("doc1.pdf")


def test_payment_signatures(monkeypatch):
    import hashlib
    import hmac
    import time

    from app import billing
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "paystack_secret_key", "sk_test_x")
    body = b'{"event":"charge.success"}'
    sig = hmac.new(b"sk_test_x", body, hashlib.sha512).hexdigest()
    assert billing.verify_paystack_signature(body, sig) and not billing.verify_paystack_signature(body, "bad")
    monkeypatch.setattr(s, "stripe_webhook_secret", "whsec_x")
    ts = str(int(time.time()))
    v1 = hmac.new(b"whsec_x", f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    assert billing.verify_stripe_signature(body, f"t={ts},v1={v1}")
    assert not billing.verify_stripe_signature(body, f"t=1,v1={v1}")  # trop ancien


def test_prices_by_country(monkeypatch):
    from app import billing
    from app.config import get_settings

    pro = billing.PLANS["pro"]
    assert billing.price_for(pro, "CM") == (35_000, "XAF")
    assert billing.price_for(pro, "KE") == (59, "USD")  # sans clé Paystack : Stripe/démo en USD
    monkeypatch.setattr(get_settings(), "paystack_secret_key", "sk")
    amount, cur = billing.price_for(pro, "KE")
    assert cur == "KES" and 6000 < amount < 9000
