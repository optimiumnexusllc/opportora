"""Collecteur rapide : httpx + BeautifulSoup, pour les portails en HTML simple."""
from __future__ import annotations

import io
import re
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from ..countries import COUNTRIES
from .base import RawTender, Source, normalize
from .netguard import Resolver, safe_get
from .textutils import extract_deadline, extract_money, extract_published

TENDER_HINT = re.compile(
    r"(appel d.offres?|avis d.appel|\baao\b|\bdao\b|\baoo\b|\baon\b|\bami\b|manifestation d.interet|"
    r"demande de (cotation|renseignements? de prix|proposition)|\bdrp\b|consultation|sollicitation|"
    r"tender|invitation (to|for) (bid|tender)|request for (proposals?|quotations?|bids|expressions? of interest)|"
    r"\brfp\b|\brfq\b|\beoi\b|\bitb\b|procurement notice|concurso|anuncio de concurso|convite)"
)
HEADERS = {"User-Agent": "OpportoraBot/1.0 (+https://opportora.com/bot; veille marches publics)"}


class HttpCollector:
    name = "http"

    def __init__(self, timeout: float = 30, max_details: int = 40, client: httpx.AsyncClient | None = None,
                 resolve: Resolver | None = None):
        self.timeout = timeout
        self.max_details = max_details
        self._client = client
        self._resolve = resolve  # résolution DNS (remplaçable dans les tests)

    async def _get(self, client: httpx.AsyncClient, url: str) -> httpx.Response:
        # adresses publiques seulement, à chaque redirection, et taille plafonnée (voir netguard)
        return await safe_get(client, url, headers=HEADERS, timeout=self.timeout, resolve=self._resolve)

    async def collect(self, source: Source) -> list[RawTender]:
        client = self._client or httpx.AsyncClient()
        try:
            page = await self._get(client, source.url)
            items = self.parse_list(page.text, source)
            for item in items[: self.max_details]:
                if item.url and item.url != source.url:
                    try:
                        item.text = await self.fetch_text(client, item.url)
                    except Exception:  # noqa: BLE001 - un détail illisible ne bloque pas la source
                        pass
                self._enrich(item)
            return items
        finally:
            if self._client is None:
                await client.aclose()

    def parse_list(self, html: str, source: Source) -> list[RawTender]:
        soup = BeautifulSoup(html, "html.parser")
        sel = source.selectors or {}
        items: list[RawTender] = []
        if sel.get("item"):
            for node in soup.select(sel["item"]):
                link = node.select_one(sel.get("link", "a"))
                title_node = node.select_one(sel["title"]) if sel.get("title") else link
                title = (title_node.get_text(" ", strip=True) if title_node else "").strip()
                if not title:
                    continue
                href = urljoin(source.url, link["href"]) if link and link.get("href") else source.url
                items.append(RawTender(source.id, source.country, source.zone, title, href,
                                       text=node.get_text(" ", strip=True)))
        else:  # heuristique : liens dont le texte (ou l'adresse) ressemble à un avis
            seen = set()
            for a in soup.find_all("a", href=True):
                title = a.get_text(" ", strip=True)
                context = a.parent.get_text(" ", strip=True) if a.parent else title
                probe = normalize(f"{title} {a['href']}")
                if len(title) < 15 or not TENDER_HINT.search(probe):
                    continue
                href = urljoin(source.url, a["href"])
                if href in seen:
                    continue
                seen.add(href)
                items.append(RawTender(source.id, source.country, source.zone, title, href, text=context))
        return items

    async def fetch_text(self, client: httpx.AsyncClient, url: str) -> str:
        r = await self._get(client, url)
        ctype = r.headers.get("content-type", "")
        if "pdf" in ctype or url.lower().endswith(".pdf"):
            return pdf_text(r.content)
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer"]):
            tag.decompose()
        main = soup.find("main") or soup.find("article") or soup.body or soup
        text = main.get_text("\n", strip=True)
        # Un avis renvoie souvent vers le DAO en PDF : on lit le premier
        pdf = next((a["href"] for a in main.find_all("a", href=True) if a["href"].lower().endswith(".pdf")), None)
        if pdf:
            try:
                text += "\n\n" + pdf_text((await self._get(client, urljoin(url, pdf))).content)
            except Exception:  # noqa: BLE001
                pass
        return text

    @staticmethod
    def _enrich(item: RawTender) -> None:
        blob = f"{item.title}\n{item.text}"
        item.deadline = item.deadline or extract_deadline(blob)
        item.published_at = item.published_at or extract_published(blob)
        if item.amount is None:
            cur = COUNTRIES[item.country].currency if item.country in COUNTRIES else ""
            item.amount, found = extract_money(blob, cur)
            item.currency = item.currency or found
        ref = re.search(r"\b(?:n[°o]|ref\.?|reference)\s*:?\s*([A-Z0-9][A-Z0-9/_.\-]{4,})", blob, re.I)
        if ref and not item.reference:
            item.reference = ref.group(1)


def pdf_text(data: bytes, max_pages: int = 25) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages])
