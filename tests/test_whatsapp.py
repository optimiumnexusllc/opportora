"""Assistant WhatsApp : signature, dédoublonnage, commandes, langues, questions libres."""
import asyncio
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import billing, whatsapp_bot
from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import Company, Match, Tender, WaMessage

SECRET = "secret-app-meta-test"
PHONE = "2250701020304"


@pytest.fixture
def setup(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_app_secret", SECRET)
    monkeypatch.setattr(s, "whatsapp_verify_token", "jeton-verif")
    sent = []
    monkeypatch.setattr(whatsapp_bot, "send", lambda phone, text: sent.append((phone, text)) or True)
    with SessionLocal() as db:
        c = db.scalar(select(Company).where(Company.name == "WA Énergie"))
        if c is None:
            c = Company(name="WA Énergie", country="CI", currency="XOF", language="fr", notify_whatsapp="+225 07 01 02 03 04")
            db.add(c)
            db.add(billing.start_trial(c, 14, "pro"))
            t = Tender(fingerprint="wa-1", source_id="t", country="CI", zone="UEMOA", title="Installation de lampadaires solaires",
                       buyer="Mairie de Bouaké", summary="Fourniture et pose de 400 lampadaires.", deadline=datetime.now(UTC) + timedelta(days=12),
                       checklist=["Attestation de régularité fiscale", "Caution de soumission"], international=True)
            db.add(t)
            db.flush()
            db.add(Match(company_id=c.id, tender_id=t.id, score=88, reasons=[]))
            db.commit()
        tid = db.scalar(select(Tender.id).where(Tender.fingerprint == "wa-1"))
    return sent, tid


def post(client, messages, secret=SECRET):
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": messages}}]}]}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post("/api/whatsapp/webhook", content=body, headers={"x-hub-signature-256": sig,
                                                                       "content-type": "application/json"})


def text(mid, body, phone=PHONE):
    return {"id": mid, "from": phone, "type": "text", "text": {"body": body}}


def test_webhook_verification(setup):
    with TestClient(app) as c:
        ok = c.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "jeton-verif", "hub.challenge": "42"})
        assert ok.text == "42"
        assert c.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "faux"}).status_code == 403


def test_signature_required(setup):
    with TestClient(app) as c:
        assert post(c, [text("x1", "liste")], secret="mauvais").status_code == 401
        assert c.post("/api/whatsapp/webhook", content=b"{}").status_code == 401


def test_commands_and_dedup(setup):
    sent, tid = setup
    with TestClient(app) as c:
        post(c, [text("m-liste", "liste")])
        assert "Installation de lampadaires" in sent[-1][1] and f"*{tid}*" in sent[-1][1]
        post(c, [text("m-liste", "liste")])  # renvoyé par Meta : ignoré
        assert len(sent) == 1
        post(c, [text("m-fiche", f"fiche {tid}")])
        assert "Mairie de Bouaké" in sent[-1][1] and "Date limite" in sent[-1][1]
        post(c, [text("m-pieces", f"pièces {tid}")])
        assert "▫️ Attestation de régularité fiscale" in sent[-1][1]
        post(c, [text("m-suivre", f"suivre {tid}")])
        assert "3 jours" in sent[-1][1]
        with SessionLocal() as db:
            assert db.scalar(select(Match.status).where(Match.tender_id == tid)) == "saved"
            assert db.scalar(select(WaMessage).where(WaMessage.wa_id == "m-liste")).company_id is not None
        post(c, [text("m-en", "help please")])
        assert "Send:" in sent[-1][1]
        post(c, [text("m-pt", "olá, ajuda")])
        assert "Escreva" in sent[-1][1]
        post(c, [text("m-ar", "مساعدة")])
        assert "أرسل" in sent[-1][1]
        post(c, [text("m-inconnu", "liste", phone="221770000000")])
        assert "n'est relié à aucun compte" in sent[-1][1]


def test_free_question_uses_ai_with_context(setup, monkeypatch):
    sent, tid = setup
    seen = {}

    async def fake_answer(question, tender, dossier, lang):
        seen.update(q=question, title=tender.title, lang=lang)
        return "La caution est indiquée à l'article 8 du dossier."

    monkeypatch.setattr(whatsapp_bot, "answer_question", fake_answer)
    with TestClient(app) as c:
        post(c, [text("q-fiche", f"fiche {tid}")])
        post(c, [text("q-question", "Quel est le montant de la caution ?")])
    assert seen["title"].startswith("Installation") and seen["lang"] == "fr"
    assert sent[-1][1].startswith("La caution")


def test_voice_note_without_ai(setup):
    sent, _ = setup
    with TestClient(app) as c:
        post(c, [{"id": "v-1", "from": PHONE, "type": "audio", "audio": {"id": "media-1"}}])
    assert "notes vocales" in sent[-1][1]


def test_parse_and_language():
    assert whatsapp_bot.parse("Fiche 42") == ("detail", 42)
    assert whatsapp_bot.parse("#42") == ("detail", 42)
    assert whatsapp_bot.parse("pièces 7") == ("docs", 7)
    assert whatsapp_bot.parse("c'est quand la visite ?")[0] == "question"
    assert whatsapp_bot.detect_lang("Qual é o prazo do concurso?") == "pt"
    assert whatsapp_bot.detect_lang("ما هو الموعد") == "ar"
    assert asyncio.run(whatsapp_bot.answer_question("x", Tender(title="t"), None, "fr")) == ""  # sans IA : rien
