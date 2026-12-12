"""Supervision des sources et activation de l'IA."""
import asyncio

import pytest

from app import health, pipeline
from app.config import get_settings
from app.db import SessionLocal
from app.engines import analyzers
from app.engines.base import RawTender, Source
from app.models import SourceHealth


def src(sid="test-http", engine="http"):
    return Source(id=sid, name="Portail test", country="SN", url="https://portail.example.sn/avis", engine=engine)


def test_analyzer_mode_auto_uses_ai_only_when_configured(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "deerflow_token", "")
    monkeypatch.setattr(s, "llm_api_key", "")
    assert analyzers.resolve_mode("auto") == "rules"
    monkeypatch.setattr(s, "deerflow_token", "dfp_...")  # valeur d'exemple : ignorée
    assert analyzers.resolve_mode("auto") == "rules"
    monkeypatch.setattr(s, "llm_api_key", "sk-reelle")
    assert analyzers.resolve_mode("auto") == "llm"
    assert isinstance(analyzers.get_analyzer("auto"), analyzers.LLMAnalyzer)
    monkeypatch.setattr(s, "deerflow_token", "dfp_abcdef")
    assert analyzers.resolve_mode("auto") == "deerflow"
    monkeypatch.setattr(s, "deerflow_token", "")
    assert analyzers.resolve_mode("deerflow") == "rules"  # demandé mais non configuré : jamais bloquant


def test_health_records_and_escalates(monkeypatch):
    monkeypatch.setattr(health, "agent_available", lambda: True)
    with SessionLocal() as db:
        h = health.record(db, "sante-1", 0, engine="http")
        assert h.status == "vide" and not h.escalated
        h = health.record(db, "sante-1", 0, engine="http")
        assert h.escalated  # deux collectes vides : confiée à l'agent IA
        h = health.record(db, "sante-1", 12, engine="http")
        assert h.status == "ok" and not h.escalated and h.last_count == 12
        for _ in range(3):
            h = health.record(db, "sante-1", 0, error="Timeout", engine="http")
        assert h.status == "erreur" and h.consecutive_failures == 3
        db.commit()
        assert any(x.source_id == "sante-1" for x in health.sick(db))


def test_agent_requires_a_model_key(monkeypatch):
    for k in health.LLM_ENV_KEYS + ("BROWSER_USE_API_KEY",):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(get_settings(), "browser_use_api_key", "")
    assert not health.agent_available()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-valeur")
    assert health.agent_available()


def test_http_failure_falls_back_to_agent(monkeypatch):
    calls = []

    class BrokenHttp:
        async def collect(self, source):
            raise ConnectionError("portail injoignable")

    async def fake_agent(source):
        calls.append(source.id)
        return [RawTender(source_id=source.id, country="SN", zone="UEMOA", title="Avis trouvé par l'agent")]

    monkeypatch.setattr(pipeline, "HttpCollector", BrokenHttp)
    monkeypatch.setattr(pipeline, "_agent", fake_agent)
    monkeypatch.setattr(health, "agent_available", lambda: True)
    items, engine = asyncio.run(pipeline.collect_source(src(), "auto"))
    assert engine == "browser_use" and items[0].title.startswith("Avis") and calls == ["test-http"]

    monkeypatch.setattr(health, "agent_available", lambda: False)
    with pytest.raises(ConnectionError):  # sans agent, l'erreur remonte et sera enregistrée
        asyncio.run(pipeline.collect_source(src(), "auto"))


def test_collect_all_records_health(monkeypatch):
    class EmptyHttp:
        async def collect(self, source):
            return []

    monkeypatch.setattr(pipeline, "HttpCollector", EmptyHttp)
    monkeypatch.setattr(health, "agent_available", lambda: False)
    with SessionLocal() as db:
        asyncio.run(pipeline.collect_all([src("sante-2")], "auto", db=db))
        h = db.get(SourceHealth, "sante-2")
        assert h.total_runs == 1 and h.status == "vide" and h.last_engine == "http"


def test_alert_admin_once_per_day(monkeypatch):
    sent = []
    monkeypatch.setattr("app.notify.send_email", lambda to, subject, html, *a, **k: sent.append(subject))
    with SessionLocal() as db:
        for _ in range(3):
            health.record(db, "sante-3", 0, error="HTTP 500")
        db.commit()
        assert health.alert_admin(db) >= 1
        assert health.alert_admin(db) == 0
    assert len(sent) == 1
