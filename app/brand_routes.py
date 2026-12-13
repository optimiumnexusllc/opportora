"""Routes publiques de la marque blanche : thème, images, manifeste, robots, plan du site, API, TLS à la demande."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import branding
from .config import get_settings
from .db import get_db
from .models import Brand, BrandAsset, BrandDomain

router = APIRouter(include_in_schema=False)
IMMUTABLE = "public, max-age=31536000, immutable"


def _brand(db: Session, slug: str) -> Brand:
    brand = db.scalar(select(Brand).where(Brand.slug == slug))
    if brand is None:
        raise HTTPException(404)
    return brand


@router.get("/theme/{slug}.css")
def theme(slug: str, db: Session = Depends(get_db)):
    bv = branding.view(_brand(db, slug), db)
    return Response(branding.theme_css(bv), media_type="text/css", headers={"Cache-Control": IMMUTABLE})


@router.get("/marque/{slug}/{kind}")
def asset(slug: str, kind: str, db: Session = Depends(get_db)):
    brand = _brand(db, slug)
    a = db.scalar(select(BrandAsset).where(BrandAsset.brand_id == brand.id, BrandAsset.kind == kind))
    if a is None:
        if kind == "favicon":  # favicon par défaut : le sceau Opportora
            return Response(status_code=307, headers={"Location": "/static/favicon.svg"})
        raise HTTPException(404)
    return Response(a.data, media_type=a.mime, headers={"Cache-Control": IMMUTABLE, "X-Content-Type-Options": "nosniff",
                                                        "Content-Security-Policy": "default-src 'none'"})


def _host_brand(request: Request) -> branding.BrandView:
    from .main import current_brand

    return current_brand(request)


@router.get("/manifest.webmanifest")
def manifest(request: Request):
    bv = _host_brand(request)
    t = bv.cfg.theme
    icon = bv.asset_url("favicon") if "favicon" in bv.assets else "/static/favicon.svg"
    data = {
        "name": bv.cfg.mobile.app_name or bv.name, "short_name": bv.name[:12], "start_url": "/app",
        "display": "standalone", "background_color": t.paper, "theme_color": t.primary,
        "lang": bv.cfg.features.default_language,
        "icons": [{"src": icon, "sizes": "any" if icon.endswith(".svg") else "256x256",
                   "type": "image/svg+xml" if icon.endswith(".svg") else "image/png"}],
    }
    return Response(json.dumps(data, ensure_ascii=False), media_type="application/manifest+json")


@router.get("/robots.txt")
def robots(request: Request):
    bv = _host_brand(request)
    if bv.cfg.seo.noindex:
        return PlainTextResponse("User-agent: *\nDisallow: /\n")
    return PlainTextResponse(
        "User-agent: *\nDisallow: /app\nDisallow: /admin\nDisallow: /api\nDisallow: /caution/\n"
        f"Disallow: /reinitialiser\nDisallow: /mot-de-passe-oublie\nDisallow: /connexion\nSitemap: {bv.base_url}/sitemap.xml\n")


SITEMAP_PAGES = (("/", "1.0", "weekly"), ("/inscription", "0.8", "monthly"), ("/cgu", "0.2", "yearly"),
                 ("/confidentialite", "0.2", "yearly"), ("/mentions-legales", "0.2", "yearly"))


@router.get("/sitemap.xml")
def sitemap(request: Request):
    """Plan du site : une entrée par page publique, avec ses variantes de langue (hreflang)."""
    from xml.sax.saxutils import escape

    bv = _host_brand(request)
    langs, default = bv.cfg.features.languages, bv.cfg.features.default_language
    lastmod = (bv.brand.updated_at or bv.brand.created_at).strftime("%Y-%m-%d")

    def href(path: str, lang: str) -> str:
        return escape(f"{bv.base_url}{path}" + ("" if lang == default else f"?lang={lang}"))

    urls = []
    for path, priority, freq in SITEMAP_PAGES:
        alternates = "".join(f'<xhtml:link rel="alternate" hreflang="{lg}" href="{href(path, lg)}"/>' for lg in langs) \
            if len(langs) > 1 else ""
        for lg in langs:
            urls.append(f"<url><loc>{href(path, lg)}</loc><lastmod>{lastmod}</lastmod><changefreq>{freq}</changefreq>"
                        f"<priority>{priority}</priority>{alternates}</url>")
    return Response('<?xml version="1.0" encoding="UTF-8"?>'
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">'
                    f"{''.join(urls)}</urlset>", media_type="application/xml")


@router.get("/api/brand", include_in_schema=True)
def api_brand(request: Request, lang: str = "fr"):
    """Configuration publique de la marque servie sur ce domaine (application mobile, intégrations)."""
    bv = _host_brand(request)
    return JSONResponse(bv.public_dict(bv.lang_ok(lang)), headers={"Cache-Control": "public, max-age=300"})


@router.get("/internal/tls-check")
def tls_check(domain: str = "", db: Session = Depends(get_db)):
    """Appelé par Caddy (réseau interne) avant d'obtenir un certificat HTTPS à la demande :
    seuls les domaines de la plateforme et les domaines de marque vérifiés sont autorisés."""
    d = branding.normalize_host(domain)
    platform = branding.normalize_host(get_settings().base_url.split("//", 1)[-1])
    if d and d == platform:
        return PlainTextResponse("ok")
    dom = db.scalar(select(BrandDomain).where(BrandDomain.domain == d, BrandDomain.verified_at.is_not(None)))
    if dom and dom.brand.status == "active":
        return PlainTextResponse("ok")
    raise HTTPException(404)
