"""Contrôle de santé des portails : joignable ? combien d'avis trouvés ? À lancer chaque semaine (ou en CI).

    python -m app.check_sources            # toutes les sources actives
    python -m app.check_sources ke-ppip bceao
Écrit un rapport JSON (sources_report.json) et affiche un tableau. Code de sortie 1 si une source vérifiée échoue.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time

from .config import get_settings
from .engines.base import load_sources
from .pipeline import collect_source


async def check(ids: list[str]) -> list[dict]:
    mode = get_settings().collector_mode
    sources = [s for s in load_sources() if not ids or s.id in ids]
    sem = asyncio.Semaphore(4)

    async def one(src):
        async with sem:
            t0 = time.monotonic()
            try:
                items = await asyncio.wait_for(collect_source(src, mode), timeout=1200)
                return {"id": src.id, "ok": True, "items": len(items), "verified": src.verified,
                        "seconds": round(time.monotonic() - t0, 1), "sample": items[0].title[:100] if items else ""}
            except Exception as exc:  # noqa: BLE001
                return {"id": src.id, "ok": False, "verified": src.verified, "error": f"{type(exc).__name__}: {exc}"[:200],
                        "seconds": round(time.monotonic() - t0, 1)}

    return await asyncio.gather(*(one(s) for s in sources))


def main() -> int:
    report = asyncio.run(check(sys.argv[1:]))
    with open("sources_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    for r in sorted(report, key=lambda r: (r["ok"], r["id"])):
        status = f"{r['items']:>4} avis" if r["ok"] else "ÉCHEC"
        print(f"{'✔' if r['ok'] and r.get('items') else '✖'} {r['id']:<22} {status:<10} {r['seconds']:>6}s  {r.get('error') or r.get('sample', '')}")
    return 1 if any(not r["ok"] and r["verified"] for r in report) else 0


if __name__ == "__main__":
    sys.exit(main())
