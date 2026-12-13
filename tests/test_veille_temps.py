"""Contre-expertise (finecomb, dimensions 17 et 18) : dates limites sans heure, veilles concurrentes."""
import asyncio
import os
from datetime import UTC, datetime

import pytest

from app import pipeline
from app.engines.collector_api import _date
from app.engines.textutils import extract_deadline


def test_date_limite_sans_heure_vaut_jusqu_a_la_fin_du_jour():
    d = extract_deadline("Date limite de remise des offres : 20 janvier 2027")
    assert d == datetime(2027, 1, 20, 23, 59, 59, tzinfo=UTC)


def test_date_api_fin_du_jour_seulement_pour_une_date_limite_sans_heure():
    assert _date("2027-01-20", deadline=True) == datetime(2027, 1, 20, 23, 59, 59, tzinfo=UTC)
    assert _date("20/01/2027", deadline=True).hour == 23
    assert _date("2027-01-20T10:00:00Z", deadline=True) == datetime(2027, 1, 20, 10, tzinfo=UTC)
    assert _date("2027-01-20") == datetime(2027, 1, 20, tzinfo=UTC)  # date de publication : inchangée


def test_marche_encore_ouvert_le_jour_de_sa_date_limite():
    """Avant la correction, un avis « date limite : aujourd'hui » était classé expiré dès 00:00 UTC."""
    today = datetime.now(UTC).date()
    deadline = extract_deadline(f"date limite {today.strftime('%d/%m/%Y')}")
    assert deadline.date() == today and deadline > datetime.now(UTC)


def test_une_seule_veille_a_la_fois(monkeypatch):
    started = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def fake(source_ids, send):
        calls.append(source_ids)
        started.set()
        await release.wait()
        return {"stats": {"ok": 1}, "errors": []}

    monkeypatch.setattr(pipeline, "_run_daily", fake)

    async def scenario():
        first = asyncio.create_task(pipeline.run_daily(None, False))
        await started.wait()
        second = await pipeline.run_daily(["x"], False)  # lancée pendant la première
        release.set()
        return await first, second

    first, second = asyncio.run(scenario())
    assert first["stats"] == {"ok": 1}
    assert second["skipped"] is True and calls == [None]
    third = asyncio.run(pipeline.run_daily(None, False))  # verrou rendu après la fin
    assert third["stats"] == {"ok": 1}


@pytest.mark.skipif(not os.environ.get("OPP_TEST_PG_URL"), reason="PostgreSQL de test non fourni")
def test_verrou_consultatif_postgresql(monkeypatch):
    from sqlalchemy import create_engine

    from app import db

    eng = create_engine(os.environ["OPP_TEST_PG_URL"])
    monkeypatch.setattr(db, "engine", eng)
    with pipeline.single_run() as a:
        with pipeline.single_run() as b:
            assert a is True and b is False
    with pipeline.single_run() as c:
        assert c is True
