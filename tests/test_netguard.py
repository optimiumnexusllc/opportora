"""Garde-fou réseau des collecteurs : pas d'adresse interne, pas de redirection vers une adresse interne,
réponses plafonnées."""
import asyncio

import httpx
import pytest

from app.engines import netguard
from app.engines.collector_http import HttpCollector
from app.engines.netguard import BlockedURL, check_url, safe_get

PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731
INTERNAL = {"metadata.internal": ["169.254.169.254"], "db": ["172.18.0.3"], "loop.example": ["127.0.0.1"],
            "v6.example": ["::1"], "mapped.example": ["::ffff:10.0.0.5"]}


def resolver(host):
    return INTERNAL.get(host, ["93.184.216.34"])


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.1:8000/", "http://[::1]/",
    "http://metadata.internal/", "http://db:5432/", "http://loop.example/", "http://v6.example/",
    "http://mapped.example/", "file:///etc/passwd", "ftp://portail.example/", "http://user:pw@portail.example/",
    "http://0.0.0.0/", "http://100.64.0.1/",
])
def test_internal_or_unsafe_addresses_are_refused(url):
    with pytest.raises(BlockedURL):
        asyncio.run(check_url(url, resolver))


def test_public_address_is_accepted():
    asyncio.run(check_url("https://marchespublics.example/avis?id=1", resolver))


def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_redirect_to_internal_address_is_refused():
    def handler(request):
        if request.url.host == "portail.example":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="secret")
    with pytest.raises(BlockedURL):
        asyncio.run(safe_get(_client(handler), "https://portail.example/avis", resolve=resolver))


def test_public_redirect_is_followed_and_body_is_capped():
    def handler(request):
        if request.url.path == "/ancien":
            return httpx.Response(301, headers={"location": "/nouveau"})
        if request.url.path == "/gros":
            return httpx.Response(200, content=b"x" * 2048)
        return httpx.Response(200, text="avis")
    r = asyncio.run(safe_get(_client(handler), "https://portail.example/ancien", resolve=resolver))
    assert r.text == "avis" and str(r.request.url).endswith("/nouveau")
    with pytest.raises(BlockedURL):
        asyncio.run(safe_get(_client(handler), "https://portail.example/gros", resolve=resolver, max_bytes=1024))


def test_too_many_redirects():
    def handler(request):
        return httpx.Response(302, headers={"location": "/boucle"})
    with pytest.raises(BlockedURL):
        asyncio.run(safe_get(_client(handler), "https://portail.example/boucle", resolve=resolver))


def test_collector_skips_internal_detail_links():
    """Un lien piégé sur un portail n'est pas lu : l'avis est gardé, sans le contenu de l'adresse interne."""
    page = ('<html><body><a href="http://169.254.169.254/latest/meta-data/iam">Avis d\'appel d\'offres n° 12 '
            'pour la fourniture de matériel</a></body></html>')
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(200, html=page)
    from app.engines.base import Source

    src = Source(id="t", name="T", country="CI", zone="UEMOA", url="https://portail.example/avis")
    items = asyncio.run(HttpCollector(client=_client(handler), resolve=resolver).collect(src))
    assert len(items) == 1 and "169.254.169.254" not in seen


def test_system_resolver_is_used_by_default(monkeypatch):
    monkeypatch.setattr(netguard, "system_resolve", lambda host: ["10.1.2.3"])
    with pytest.raises(BlockedURL):
        asyncio.run(check_url("https://n-importe-quoi.example/"))
