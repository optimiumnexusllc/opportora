"""Supervision des sources par un agent : état de chaque portail, bascule automatique vers l'agent
de navigation IA quand la lecture simple échoue ou ne trouve plus rien, alerte de l'exploitant."""
from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import SourceHealth

log = logging.getLogger("opportora.health")

ESCALATE_AFTER = 2  # échecs ou collectes vides consécutifs avant de confier la source à l'agent IA
ALERT_FAILURES = 3  # échecs consécutifs avant d'alerter l'exploitant
ALERT_EMPTY = 7  # jours consécutifs sans aucun avis avant d'alerter
LLM_ENV_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY")


def agent_available() -> bool:
    """L'agent de navigation Browser-Use a besoin d'un modèle d'IA (clé dans l'environnement) ou de Browser Use Cloud."""
    s = get_settings()
    keys = [s.browser_use_api_key, os.environ.get("BROWSER_USE_API_KEY", "")] + [os.environ.get(k, "") for k in LLM_ENV_KEYS]
    return any(k and not k.endswith("...") for k in keys)


def ai_status() -> dict:
    """Ce qui est réellement actif, pour la console et la documentation d'exploitation."""
    from .engines.analyzers import resolve_mode

    s = get_settings()
    return {"analyzer": resolve_mode(s.analyzer_mode), "analyzer_setting": s.analyzer_mode,
            "agent": agent_available(), "collector_mode": s.collector_mode}


def get(db: Session, source_id: str) -> SourceHealth:
    h = db.get(SourceHealth, source_id)
    if h is None:
        h = SourceHealth(source_id=source_id, last_count=0, total_runs=0, consecutive_failures=0,
                         consecutive_empty=0, last_engine="", last_error="", escalated=False)
        db.add(h)
        db.flush()
    return h


def snapshot(db: Session) -> dict[str, SourceHealth]:
    return {h.source_id: h for h in db.scalars(select(SourceHealth))}


def should_escalate(h: SourceHealth | None) -> bool:
    return bool(h and (h.escalated or h.consecutive_failures >= ESCALATE_AFTER or h.consecutive_empty >= ESCALATE_AFTER))


def record(db: Session, source_id: str, count: int, error: str = "", engine: str = "") -> SourceHealth:
    now = datetime.now(UTC)
    h = get(db, source_id)
    h.last_run_at, h.total_runs, h.last_engine = now, (h.total_runs or 0) + 1, engine
    if error:
        h.consecutive_failures = (h.consecutive_failures or 0) + 1
        h.last_error = error[:500]
    else:
        h.consecutive_failures, h.last_error = 0, ""
        h.last_count = count
        if count:
            h.last_ok_at, h.consecutive_empty, h.alerted_at = now, 0, None
            if engine != "browser_use":
                h.escalated = False  # la lecture simple refonctionne
        else:
            h.consecutive_empty = (h.consecutive_empty or 0) + 1
    if should_escalate(h) and engine != "browser_use" and agent_available():
        h.escalated = True
    return h


def sick(db: Session) -> list[SourceHealth]:
    return [h for h in db.scalars(select(SourceHealth))
            if h.consecutive_failures >= ALERT_FAILURES or h.consecutive_empty >= ALERT_EMPTY]


def alert_admin(db: Session) -> int:
    """Un e-mail par jour au plus à l'exploitant, listant les sources en panne depuis plusieurs jours."""
    from .notify import send_email

    now = datetime.now(UTC)
    due = [h for h in sick(db) if not h.alerted_at or h.alerted_at.replace(tzinfo=h.alerted_at.tzinfo or UTC)
           < now - timedelta(days=1)]
    if not due:
        return 0
    rows = "".join(f"<li><strong>{h.source_id}</strong> : {h.status}, {h.consecutive_failures} échec(s), "
                   f"{h.consecutive_empty} collecte(s) vide(s). {h.last_error[:160]}</li>" for h in due)
    try:
        send_email(get_settings().admin_email, f"Opportora : {len(due)} source(s) à vérifier",
                   f"<p>Ces sources ne fournissent plus d'avis :</p><ul>{rows}</ul>"
                   "<p>Console › Sources et veille.</p>")
    except Exception:  # noqa: BLE001
        log.exception("alerte des sources non envoyée")
        return 0
    for h in due:
        h.alerted_at = now
    db.commit()
    return len(due)
