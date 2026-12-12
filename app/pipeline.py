"""Veille quotidienne : collecte → dédoublonnage → analyse → rapprochement → envoi."""
from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .billing import is_active
from .config import get_settings
from .db import SessionLocal
from .engines.analyzers import RulesAnalyzer, get_analyzer
from .engines.base import RawTender, Source, load_sources
from .engines.collector_api import OCDSCollector, WorldBankCollector
from .engines.collector_http import HttpCollector
from .engines.openness import international_status, needs_local_partner
from .fx import to_usd
from .matching import is_match
from .models import Company, Match, Run, Tender
from .notify import deliver

log = logging.getLogger("sikatenders.pipeline")

# Sources dont les avis sont, par principe, ouverts à la concurrence internationale
INTERNATIONAL_SOURCES = ("worldbank", "afdb", "ungm", "undp", "isdb", "afreximbank", "au")


async def collect_source(source: Source, mode: str) -> list[RawTender]:
    """Choisit le moteur : API structurée si disponible, HTTP pour les pages simples, Browser-Use sinon."""
    if source.engine == "worldbank":
        return await WorldBankCollector().collect(source)
    if source.engine == "ocds":
        return await OCDSCollector().collect(source)
    use_agent = mode == "browser_use" or (mode == "auto" and source.engine == "browser_use")
    if not use_agent:
        items = await HttpCollector().collect(source)
        if items or mode != "auto":
            return items
    from .engines.collector_browseruse import BrowserUseCollector

    return await BrowserUseCollector().collect(source)


async def collect_all(sources: list[Source], mode: str, concurrency: int = 4) -> tuple[list[RawTender], list[str]]:
    sem = asyncio.Semaphore(concurrency)
    errors: list[str] = []

    async def one(src: Source) -> list[RawTender]:
        async with sem:
            try:
                return await collect_source(src, mode)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{src.id}: {type(exc).__name__}: {exc}"[:300])
                return []

    batches = await asyncio.gather(*(one(s) for s in sources))
    return [t for b in batches for t in b], errors


async def store_and_analyze(db: Session, raws: list[RawTender], analyzer=None) -> list[Tender]:
    analyzer = analyzer or get_analyzer()
    fallback = RulesAnalyzer()
    known = set(db.scalars(select(Tender.fingerprint).where(Tender.fingerprint.in_([r.fingerprint for r in raws]))))
    new: list[Tender] = []
    for raw in raws:
        if raw.fingerprint in known:
            continue
        known.add(raw.fingerprint)
        try:
            a = await analyzer.analyze(raw)
        except Exception:  # noqa: BLE001 - le moteur IA tombe : on garde l'analyse par règles
            log.exception("analyse %s échouée, repli sur les règles", analyzer.name)
            a = await fallback.analyze(raw)
        t = Tender(
            fingerprint=raw.fingerprint, source_id=raw.source_id, country=raw.country, zone=raw.zone,
            reference=raw.reference, title=raw.title, buyer=a.buyer or raw.buyer, url=raw.url,
            published_at=raw.published_at, deadline=a.deadline or raw.deadline, amount=a.amount or raw.amount,
            currency=a.currency or raw.currency, raw_text=raw.text[:50000], summary=a.summary,
            summary_en=a.summary_en, checklist=a.checklist, checklist_en=a.checklist_en,
            categories=a.categories, analysis_engine=a.engine,
        )
        t.amount_usd = to_usd(t.amount, t.currency)
        blob = f"{raw.title}\n{raw.text}"
        t.international = international_status(blob, source_international=raw.zone == "INTERNATIONAL"
                                               or raw.source_id.startswith(INTERNATIONAL_SOURCES))
        t.local_partner = needs_local_partner(blob)
        db.add(t)
        new.append(t)
    db.commit()
    return new


def match_and_deliver(db: Session, tenders: list[Tender], send: bool = True) -> dict:
    stats = {"matches": 0, "companies_notified": 0}
    for company in db.scalars(select(Company)):
        if company.suspended or not is_active(company):
            continue
        fresh: list[Match] = []
        for t in tenders:
            ok, sc, reasons = is_match(company, t)
            if ok:
                m = Match(company_id=company.id, tender_id=t.id, score=sc, reasons=reasons, tender=t)
                db.add(m)
                fresh.append(m)
        db.commit()
        stats["matches"] += len(fresh)
        if send and fresh:
            fresh.sort(key=lambda m: m.score, reverse=True)
            deliver(company, fresh)
            now = datetime.now(UTC)
            for m in fresh:
                m.delivered_at = now
            db.commit()
            stats["companies_notified"] += 1
    return stats


async def run_daily(source_ids: list[str] | None = None, send: bool = True) -> dict:
    s = get_settings()
    sources = [x for x in load_sources() if not source_ids or x.id in source_ids]
    with SessionLocal() as db:
        run = Run()
        db.add(run)
        db.commit()
        raws, errors = await collect_all(sources, s.collector_mode)
        new = await store_and_analyze(db, raws)
        stats = {"sources": len(sources), "collected": len(raws), "new": len(new)}
        stats |= match_and_deliver(db, new, send=send)
        run.stats, run.errors, run.finished_at = stats, errors, datetime.now(UTC)
        db.commit()
        log.info("veille terminée %s (%d erreurs)", stats, len(errors))
        return {"stats": stats, "errors": errors}


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)
    from .db import init_db

    init_db()
    print(asyncio.run(run_daily(sys.argv[1:] or None)))
