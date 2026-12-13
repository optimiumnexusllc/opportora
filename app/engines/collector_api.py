"""Collecteurs d'API structurées : plus fiables que la lecture de pages, à privilégier dès qu'elles existent.

- WorldBankCollector : API publique des avis de marchés de la Banque mondiale (sans clé)
- OCDSCollector      : tout portail publiant au standard Open Contracting (OCDS), ex. eTenders Afrique du Sud
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx

from ..countries import COUNTRIES, code_from_name, world_code_from_name, zone_of
from .base import RawTender, Source
from .collector_http import HEADERS
from .textutils import end_of_day


def _date(value, deadline: bool = False) -> datetime | None:
    """Date d'une API ; pour une date limite donnée sans heure, la fin du jour (voir textutils.end_of_day)."""
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    for fmt in (None, "%d-%b-%Y", "%Y-%m-%d", "%d/%m/%Y", "%b %d, %Y"):
        try:
            d = datetime.fromisoformat(text) if fmt is None else datetime.strptime(text[:11], fmt)
            d = d if d.tzinfo else d.replace(tzinfo=UTC)
            date_only = fmt is not None or ("T" not in text and ":" not in text)
            return end_of_day(d) if deadline and date_only else d
        except ValueError:
            continue
    return None


def _first(d: dict, *keys, default=""):
    for k in keys:
        v = d.get(k)
        if v:
            return v
    return default


class WorldBankCollector:
    """Avis récents (appels d'offres, AMI, préqualifications) des projets financés en Afrique."""

    name = "worldbank"
    NOTICE_TYPES = ("Invitation for Bids", "Request for Expression of Interest", "General Procurement Notice",
                    "Invitation for Prequalification", "Request for Bids", "Request for Proposals")

    def __init__(self, days_back: int = 3, rows: int = 500, client: httpx.AsyncClient | None = None):
        self.days_back, self.rows, self._client = days_back, rows, client

    async def collect(self, source: Source) -> list[RawTender]:
        since = (datetime.now(UTC) - timedelta(days=self.days_back)).strftime("%Y-%m-%d")
        world_scope = source.params.get("_scope") == "world"  # avis hors d'Afrique (pour les PME africaines)
        params = {"format": "json", "rows": self.rows, "os": 0, "srt": "submission_date", "order": "desc",
                  "strdate": since, "apilang": "en", **{k: v for k, v in source.params.items() if not k.startswith("_")}}
        client = self._client or httpx.AsyncClient()
        try:
            r = await client.get(source.url, params=params, headers=HEADERS, timeout=60)
            r.raise_for_status()
            data = r.json()
        finally:
            if self._client is None:
                await client.aclose()
        notices = data.get("procnotices") or []
        if isinstance(notices, dict):
            notices = list(notices.values())
        out = []
        for n in notices:
            cname = _first(n, "project_ctry_name", "countryshortname", "country")
            code = code_from_name(cname)
            if world_scope:  # seulement les pays hors d'Afrique (l'Afrique a sa propre source)
                if code in COUNTRIES:
                    continue
                code = world_code_from_name(cname) or "XX"
            elif code not in COUNTRIES:
                continue
            ntype = _first(n, "notice_type")
            if ntype and not any(t.lower() in ntype.lower() for t in self.NOTICE_TYPES):
                continue  # attributions de contrats, etc.
            nid = _first(n, "id")
            out.append(RawTender(
                source_id=source.id, country=code, zone=zone_of(code),
                title=_first(n, "bid_description", "project_name", default="Avis Banque mondiale").strip(),
                url=f"https://projects.worldbank.org/en/projects-operations/procurement-detail/{nid}" if nid else "",
                reference=_first(n, "bid_reference_no", "id"),
                buyer=_first(n, "contact_organization", "borrower", "project_name"),
                published_at=_date(_first(n, "noticedate", "submission_date")),
                deadline=_date(_first(n, "submission_deadline_date", "deadline_date"), deadline=True),
                text=f"{ntype}. Projet : {_first(n, 'project_name')} ({_first(n, 'project_id')}). "
                     f"Méthode : {_first(n, 'procurement_method_name', 'procurement_method')}. "
                     f"{_first(n, 'notice_text')}"[:20000],
            ))
        return out


class OCDSCollector:
    """Lit les releases OCDS publiées sur une période (pagination par `links.next`)."""

    name = "ocds"

    def __init__(self, days_back: int = 3, max_pages: int = 20, client: httpx.AsyncClient | None = None):
        self.days_back, self.max_pages, self._client = days_back, max_pages, client
        self.releases: list[dict] = []  # toutes les releases lues (les attributions servent à la base des résultats)

    async def collect(self, source: Source) -> list[RawTender]:
        now = datetime.now(UTC)
        params = {"PageNumber": 1, "PageSize": 100,
                  "dateFrom": (now - timedelta(days=self.days_back)).strftime("%Y-%m-%d"),
                  "dateTo": now.strftime("%Y-%m-%d"), **source.params}
        client = self._client or httpx.AsyncClient()
        releases: list[dict] = []
        try:
            url: str | None = source.url
            for _ in range(self.max_pages):
                r = await client.get(url, params=params if url == source.url else None, headers=HEADERS, timeout=60)
                r.raise_for_status()
                data = r.json()
                releases += data.get("releases") or []
                url = (data.get("links") or {}).get("next")
                if not url or urlsplit(url).netloc != urlsplit(source.url).netloc:
                    break  # page suivante : seulement sur le même serveur que la source
        finally:
            if self._client is None:
                await client.aclose()
        self.releases = releases
        out = []
        for rel in releases:
            t = rel.get("tender") or {}
            if t.get("status") and t["status"] not in ("active", "planned"):
                continue  # on ne garde que les procédures ouvertes
            value = (t.get("value") or {}).get("amount")
            docs = [d.get("url") for d in t.get("documents") or [] if d.get("url")]
            out.append(RawTender(
                source_id=source.id, country=source.country, zone=source.zone,
                title=(t.get("title") or t.get("description") or "").strip()[:500] or rel.get("ocid", ""),
                url=docs[0] if docs else "",
                reference=t.get("id") or rel.get("ocid", ""),
                buyer=(rel.get("buyer") or {}).get("name") or (t.get("procuringEntity") or {}).get("name", ""),
                published_at=_date(rel.get("date")),
                deadline=_date((t.get("tenderPeriod") or {}).get("endDate"), deadline=True),
                amount=float(value) if value else None,
                text=f"{t.get('description', '')}\nCatégorie : {t.get('mainProcurementCategory', '')}"
                     f"\nMéthode : {t.get('procurementMethodDetails') or t.get('procurementMethod', '')}",
            ))
        return out
