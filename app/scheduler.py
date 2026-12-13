"""Processus planificateur : lance la veille chaque jour à l'heure configurée (fuseau Afrique)."""
import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import get_settings
from .db import init_db
from .pipeline import run_daily


def _purge() -> None:
    from .db import SessionLocal
    from .privacy import purge

    with SessionLocal() as db:
        purge(db)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    s = get_settings()
    init_db()
    sched = AsyncIOScheduler(timezone=s.timezone)
    # Lundi→samedi : la plupart des portails publient en jours ouvrables
    sched.add_job(run_daily, CronTrigger(day_of_week="mon-sat", hour=s.daily_run_hour, minute=7),
                  id="veille-quotidienne", max_instances=1, coalesce=True, misfire_grace_time=3600)
    # Durées de conservation des données personnelles (voir app/privacy.py et la politique de confidentialité)
    sched.add_job(_purge, CronTrigger(hour=3, minute=47), id="purge-donnees", max_instances=1, coalesce=True,
                  misfire_grace_time=6 * 3600)
    sched.start()
    logging.getLogger("opportora").info("Planificateur actif : veille à %02d:07 (%s)", s.daily_run_hour, s.timezone)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
