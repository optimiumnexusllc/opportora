"""Veille quotidienne : collecte → dédoublonnage → analyse → rapprochement → envoi."""
from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import health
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

log = logging.getLogger("opportora.pipeline")

# Sources dont les avis sont, par principe, ouverts à la concurrence internationale
INTERNATIONAL_SOURCES = ("worldbank", "afdb", "ungm", "undp", "isdb", "afreximbank", "au")


async def _agent(source: Source) -> list[RawTender]:
    from .engines.collector_browseruse import BrowserUseCollector

    return await BrowserUseCollector().collect(source)


async def collect_source(source: Source, mode: str, escalate: bool = False,
                         award_sink: list | None = None) -> tuple[list[RawTender], str]:
    """Choisit le moteur et renvoie (avis, moteur utilisé) : API structurée si disponible, lecture HTTP pour
    les pages simples, agent de navigation IA (Browser-Use) pour les portails complexes, ou quand la lecture
    simple échoue ou ne trouve rien (bascule décidée par la supervision des sources)."""
    if source.engine == "worldbank":
        return await WorldBankCollector().collect(source), "api"
    if source.engine == "ocds":
        collector = OCDSCollector()
        items = await collector.collect(source)
        if award_sink is not None:
            from .awards import from_ocds

            award_sink.extend((source.id, row) for row in from_ocds(collector.releases, source.country))
        return items, "api"
    agent_ok = health.agent_available()
    use_agent = agent_ok and (mode == "browser_use" or (mode == "auto" and (source.engine == "browser_use" or escalate)))
    if use_agent:
        return await _agent(source), "browser_use"
    try:
        items = await HttpCollector().collect(source)
    except Exception:
        if mode == "auto" and agent_ok:
            return await _agent(source), "browser_use"
        raise
    if not items and mode == "auto" and agent_ok:
        return await _agent(source), "browser_use"
    return items, "http"


async def collect_all(sources: list[Source], mode: str, concurrency: int = 4,
                      db: Session | None = None, award_sink: list | None = None) -> tuple[list[RawTender], list[str]]:
    """Collecte en parallèle ; l'état de chaque source est enregistré pour la supervision."""
    sem = asyncio.Semaphore(concurrency)
    errors: list[str] = []
    states = health.snapshot(db) if db is not None else {}
    outcomes: list[tuple[str, int, str, str]] = []

    async def one(src: Source) -> list[RawTender]:
        async with sem:
            try:
                items, engine = await collect_source(src, mode, health.should_escalate(states.get(src.id)), award_sink)
                outcomes.append((src.id, len(items), "", engine))
                return items
            except Exception as exc:  # noqa: BLE001
                msg = f"{src.id}: {type(exc).__name__}: {exc}"[:300]
                errors.append(msg)
                outcomes.append((src.id, 0, msg, ""))
                return []

    batches = await asyncio.gather(*(one(s) for s in sources))
    if db is not None:
        for source_id, count, error, engine in outcomes:
            health.record(db, source_id, count, error, engine)
        db.commit()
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
        from .gonogo import extract_requirements

        t.requirements = extract_requirements(blob)  # critères de qualification lus dans l'avis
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


def backfill_company(db: Session, company: Company, days: int = 60, limit: int = 300) -> int:
    """Rattrapage : propose à une entreprise les marchés déjà collectés et encore ouverts (inscription,
    changement de profil). Sans envoi d'alerte : ils apparaissent dans son espace."""
    if company.suspended:
        return 0
    now = datetime.now(UTC)
    known = set(db.scalars(select(Match.tender_id).where(Match.company_id == company.id)))
    recent = db.scalars(select(Tender).where(Tender.collected_at >= now - timedelta(days=days))
                        .order_by(Tender.id.desc()).limit(2000))
    added = 0
    for t in recent:
        if t.id in known:
            continue
        if t.deadline is not None and t.deadline.replace(tzinfo=t.deadline.tzinfo or UTC) < now:
            continue
        ok, sc, reasons = is_match(company, t)
        if ok:
            db.add(Match(company_id=company.id, tender_id=t.id, score=sc, reasons=reasons, tender=t,
                         delivered_at=now))
            added += 1
            if added >= limit:
                break
    db.commit()
    from .plans import match_plans

    match_plans(db, companies=[company])  # marchés prévus correspondant au profil
    return added


def send_plan_alerts(db: Session) -> int:
    """Alerte anticipée : marchés prévus dans les plans de passation, pas encore signalés."""
    from .notify import send_plan_alert
    from .plans import due_alerts

    now = datetime.now(UTC)
    sent = 0
    for company_id, matches in due_alerts(db).items():
        company = db.get(Company, company_id)
        if company is None or company.suspended or not is_active(company):
            continue
        try:
            send_plan_alert(company, sorted(matches, key=lambda m: (m.plan.planned_launch is None, m.plan.planned_launch)))
            sent += 1
        except Exception:  # noqa: BLE001
            log.exception("alerte des marchés prévus pour %s", company.name)
        for m in matches:
            m.notified_at = now
    db.commit()
    return sent


def send_reminders(db: Session, deadline_days: int = 3, trial_days: int = 3) -> dict:
    """Rappels quotidiens : dates limites des appels d'offres suivis (J-3) et fin d'essai gratuit (J-3)."""
    from .models import Subscription
    from .notify import deliver_deadline_reminder, send_trial_reminder, send_vault_reminder
    from .vault import expiring

    now = datetime.now(UTC)
    stats = {"deadline_reminders": 0, "trial_reminders": 0, "vault_reminders": 0}
    due = db.scalars(select(Match).join(Tender).where(
        Match.status.in_(("saved", "new")), Match.reminded_at.is_(None), Tender.deadline.is_not(None),
        Tender.deadline > now, Tender.deadline <= now + timedelta(days=deadline_days)))
    by_company: dict[int, list[Match]] = {}
    for m in due:
        if m.status == "saved" or m.score >= 70:  # suivis, ou très pertinents jamais ouverts
            by_company.setdefault(m.company_id, []).append(m)
    for company_id, matches in by_company.items():
        company = db.get(Company, company_id)
        if company is None or company.suspended or not is_active(company):
            continue
        try:
            deliver_deadline_reminder(company, sorted(matches, key=lambda m: m.tender.deadline))
            stats["deadline_reminders"] += 1
        except Exception:  # noqa: BLE001
            log.exception("rappel de date limite pour %s", company.name)
        for m in matches:
            m.reminded_at = now
    trials = db.scalars(select(Subscription).where(
        Subscription.status == "trial", Subscription.reminder_sent_at.is_(None),
        Subscription.current_period_end > now, Subscription.current_period_end <= now + timedelta(days=trial_days)))
    for sub in trials:
        company = sub.company
        if company is None or company.suspended:
            continue
        end = sub.current_period_end.replace(tzinfo=sub.current_period_end.tzinfo or UTC)
        try:
            send_trial_reminder(company, max(1, (end - now).days))
            stats["trial_reminders"] += 1
        except Exception:  # noqa: BLE001
            log.exception("rappel de fin d'essai pour %s", company.name)
        sub.reminder_sent_at = now
    by_owner: dict[int, list] = {}
    for doc in expiring(db):
        by_owner.setdefault(doc.company_id, []).append(doc)
    for company_id, docs in by_owner.items():
        company = db.get(Company, company_id)
        if company is None or company.suspended:
            continue
        try:
            send_vault_reminder(company, docs)
            stats["vault_reminders"] += 1
        except Exception:  # noqa: BLE001
            log.exception("rappel du coffre-fort pour %s", company.name)
        for doc in docs:
            doc.reminded_at = now
    db.commit()
    return stats


RUN_LOCK_KEY = 7_017_210  # verrou consultatif PostgreSQL : une seule veille à la fois, tous processus confondus
_LOCAL_RUN_LOCK = threading.Lock()


@contextmanager
def single_run() -> Iterator[bool]:
    """Vrai si cette veille a pris le verrou. Le planificateur, le bouton de la console et l'API peuvent la
    lancer en même temps : deux veilles parallèles inséreraient les mêmes avis (violation d'unicité) et
    enverraient deux fois les alertes et les rappels. Le verrou PostgreSQL est tenu par une connexion dédiée,
    car un verrou de session appartient à la connexion et la session ORM rend la sienne au pool à chaque commit."""
    from .db import engine

    if engine.dialect.name != "postgresql":
        got = _LOCAL_RUN_LOCK.acquire(blocking=False)
        try:
            yield got
        finally:
            if got:
                _LOCAL_RUN_LOCK.release()
        return
    with engine.connect() as conn:
        got = bool(conn.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": RUN_LOCK_KEY}))
        conn.commit()
        try:
            yield got
        finally:
            if got:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": RUN_LOCK_KEY})
                conn.commit()


async def run_daily(source_ids: list[str] | None = None, send: bool = True) -> dict:
    with single_run() as got:
        if not got:
            log.warning("veille ignorée : une autre veille est déjà en cours")
            return {"stats": {}, "errors": ["veille déjà en cours"], "skipped": True}
        return await _run_daily(source_ids, send)


async def _run_daily(source_ids: list[str] | None, send: bool) -> dict:
    s = get_settings()
    sources = [x for x in load_sources() if not source_ids or x.id in source_ids]
    with SessionLocal() as db:
        run = Run()
        db.add(run)
        db.commit()
        award_rows: list = []
        raws, errors = await collect_all(sources, s.collector_mode, db=db, award_sink=award_rows)
        new = await store_and_analyze(db, raws)
        from .plans import link_tenders

        stats_links = link_tenders(db, new)  # avis publiés de marchés prévus
        stats = {"sources": len(sources), "collected": len(raws), "new": len(new), "plans_published": stats_links}
        from . import awards

        by_source: dict[str, list] = {}
        for source_id, row in award_rows:
            by_source.setdefault(source_id, []).append(row)
        stats["awards"] = sum(awards.save(db, sid, rows) for sid, rows in by_source.items())
        if not source_ids:  # veille complète : attributions des bailleurs
            stats["awards_sources"] = await awards.collect(db)
        stats |= match_and_deliver(db, new, send=send)
        if send:
            stats |= send_reminders(db)
            stats["sources_alerted"] = health.alert_admin(db)
            stats["plan_alerts"] = send_plan_alerts(db)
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
