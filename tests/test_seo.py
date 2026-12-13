"""Référencement du site public : adresse canonique et variantes de langue, aperçus de partage (WhatsApp,
LinkedIn), données structurées, robots.txt et plan du site."""
import json
import re

from fastapi.testclient import TestClient

from app.main import app


def test_home_has_canonical_hreflang_sharing_and_structured_data():
    with TestClient(app) as c:
        fr, en = c.get("/").text, c.get("/?lang=en").text
    assert re.search(r'<link rel="canonical" href="[^"]+/">', fr)
    assert re.search(r'<link rel="canonical" href="[^"]+/\?lang=en">', en) and '<html lang="en"' in en
    for lang in ("fr", "en", "x-default"):
        assert f'hreflang="{lang}"' in fr
    for prop in ("og:title", "og:description", "og:url", "og:image", "og:locale"):
        assert f'property="{prop}"' in fr, prop
    assert 'content="en_US"' in en
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', fr, re.S).group(1))
    kinds = {g["@type"] for g in ld["@graph"]}
    assert kinds == {"Organization", "WebSite", "SoftwareApplication"}
    offers = next(g for g in ld["@graph"] if g["@type"] == "SoftwareApplication")["offers"]
    assert {o["priceCurrency"] for o in offers} == {"XOF", "EUR", "USD"} and all(o["price"] > 0 for o in offers)
    assert fr.count("<title>") == 1 and len(re.search(r"<title>(.*?)</title>", fr).group(1)) <= 70


def test_robots_sitemap_and_error_pages():
    with TestClient(app) as c:
        robots = c.get("/robots.txt").text
        sitemap = c.get("/sitemap.xml")
        missing = c.get("/page-inexistante", headers={"accept": "text/html"})
        og = c.get("/static/og.png")
    for path in ("/app", "/admin", "/api", "/caution/", "/reinitialiser"):
        assert f"Disallow: {path}" in robots
    assert "Sitemap: " in robots
    body = sitemap.text
    assert sitemap.headers["content-type"].startswith("application/xml")
    assert "<loc>" in body and "hreflang" in body and "/connexion" not in body and "/app" not in body
    assert missing.status_code == 404 and 'content="noindex"' in missing.text
    assert og.status_code == 200 and og.content[:8] == b"\x89PNG\r\n\x1a\n"
