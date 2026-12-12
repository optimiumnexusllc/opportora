"""Collecteur agentique : Browser-Use (https://github.com/browser-use/browser-use, MIT).

Utilisé pour les portails dynamiques (SYGOMAP, COLEPS, SIGMAP...) : l'agent ouvre le portail,
trouve la liste des avis récents, parcourt la pagination et renvoie une liste structurée.
API utilisée : browser-use==1.0.12 (Agent + output_model_schema + Browser).
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, Field

from ..config import get_settings
from .base import RawTender, Source
from .textutils import extract_deadline, extract_money, extract_published


class TenderItem(BaseModel):
    title: str = Field(description="Objet de l'appel d'offres, tel qu'écrit sur le portail")
    url: str = Field(default="", description="Lien absolu vers l'avis ou le DAO")
    reference: str = Field(default="", description="Numéro de l'avis (ex. AONO N°013/...)")
    buyer: str = Field(default="", description="Autorité contractante / maître d'ouvrage")
    published: str = Field(default="", description="Date de publication JJ/MM/AAAA")
    deadline: str = Field(default="", description="Date limite de dépôt JJ/MM/AAAA")
    amount: float | None = Field(default=None, description="Montant ou budget si affiché")
    currency: str = Field(default="", description="Code ISO de la monnaie du montant (XOF, NGN, KES, USD...)")
    excerpt: str = Field(default="", description="Résumé court ou extrait de l'avis (300 caractères max)")


class TenderList(BaseModel):
    tenders: list[TenderItem]


TASK = """Tu es un agent de veille des marchés publics africains.
Ouvre {url} ({name}).
Trouve la page qui liste les avis d'appels d'offres, avis d'appel à manifestation d'intérêt
et demandes de cotation les plus récents (publiés depuis le {since}).
Parcours au plus {pages} pages de résultats. Pour chaque avis, relève : objet, lien absolu,
référence, autorité contractante, date de publication, date limite de dépôt, montant si affiché
et un court extrait. Le portail peut être en français, anglais, portugais ou arabe : recopie les
informations dans la langue d'origine. Ne te connecte à aucun compte, ne remplis aucun formulaire d'inscription,
ne télécharge rien d'autre que des pages publiques. Si le portail est indisponible, renvoie une liste vide."""


class BrowserUseCollector:
    name = "browser_use"

    def __init__(self, days_back: int = 3, max_pages: int = 3, max_steps: int = 40):
        self.days_back = days_back
        self.max_pages = max_pages
        self.max_steps = max_steps

    async def collect(self, source: Source) -> list[RawTender]:
        try:
            from browser_use import Agent, Browser
        except ImportError as exc:  # pragma: no cover - dépendance optionnelle
            raise RuntimeError("browser-use n'est pas installé : pip install 'browser-use==1.0.12'") from exc

        s = get_settings()
        since = (datetime.now(UTC) - timedelta(days=self.days_back)).strftime("%d/%m/%Y")
        domain = source.url.split("/")[2].removeprefix("www.")
        allowed = [domain, f"*.{domain}"]  # l'agent reste sur le portail officiel
        browser = (
            Browser("chromium", headless=True, allowed_domains=allowed)
            if s.browser_use_local
            else Browser(allowed_domains=allowed, live_view=False, cloud_proxy_country_code=None)
        )
        agent = Agent(
            TASK.format(url=source.url, name=source.name, since=since, pages=self.max_pages),
            llm=s.browser_use_llm,
            browser=browser,
            output_model_schema=TenderList,
            judge=False,
        )
        result = await agent.run(max_steps=self.max_steps, timeout=900)
        data = result.structured_output
        if data is None:
            return []
        if isinstance(data, dict):
            data = TenderList.model_validate(data)
        return [self._to_raw(source, t) for t in data.tenders if t.title.strip()]

    @staticmethod
    def _to_raw(source: Source, t: TenderItem) -> RawTender:
        return RawTender(
            source_id=source.id,
            country=source.country,
            zone=source.zone,
            title=t.title.strip(),
            url=t.url or source.url,
            reference=t.reference,
            buyer=t.buyer,
            published_at=extract_published(t.published) if t.published else None,
            deadline=extract_deadline(f"date limite {t.deadline}") if t.deadline else None,
            amount=t.amount or extract_money(t.excerpt)[0],
            currency=t.currency.upper()[:3],
            text=t.excerpt,
        )
