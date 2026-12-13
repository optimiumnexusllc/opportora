"""Garde-fou réseau des collecteurs.

Les collecteurs suivent des liens trouvés sur des portails tiers. Une page piégée ou une redirection pourrait
sinon faire lire au serveur une adresse interne : base de données, DeerFlow, métadonnées de l'hébergeur.
Seules les adresses http(s) qui résolvent vers des adresses IP publiques sont acceptées, à chaque redirection,
et la taille des réponses est plafonnée.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urljoin, urlsplit

import httpx

MAX_BYTES = 15 * 1024 * 1024  # un dossier d'appel d'offres en PDF dépasse rarement quelques Mo
MAX_REDIRECTS = 5

Resolver = Callable[[str], list[str]]


class BlockedURL(ValueError):
    """Adresse refusée par le garde-fou (schéma, adresse non publique, taille, redirections)."""


def system_resolve(host: str) -> list[str]:
    return sorted({ai[4][0] for ai in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})


def is_public(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if addr.version == 6 and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


async def check_url(url: str, resolve: Resolver | None = None) -> None:
    """Lève BlockedURL si l'adresse n'est pas une adresse web publique."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedURL(f"schéma refusé : {parts.scheme or '?'}")
    if parts.username or parts.password:
        raise BlockedURL("identifiants dans l'adresse")
    host = parts.hostname
    try:
        ips = [str(ipaddress.ip_address(host))]  # adresse IP écrite directement
    except ValueError:
        try:
            ips = await asyncio.get_running_loop().run_in_executor(None, resolve or system_resolve, host)
        except OSError as exc:
            raise BlockedURL(f"nom introuvable : {host}") from exc
    if not ips or not all(is_public(ip) for ip in ips):
        raise BlockedURL(f"adresse non publique : {host}")


async def safe_get(client: httpx.AsyncClient, url: str, *, headers: dict | None = None, timeout: float = 30,
                   resolve: Resolver | None = None, max_bytes: int = MAX_BYTES) -> httpx.Response:
    """GET avec contrôle de chaque saut de redirection et réponse plafonnée."""
    for _ in range(MAX_REDIRECTS + 1):
        await check_url(url, resolve)
        async with client.stream("GET", url, headers=headers, follow_redirects=False, timeout=timeout) as r:
            if r.is_redirect and r.headers.get("location"):
                url = urljoin(str(r.url), r.headers["location"])
                continue
            r.raise_for_status()
            declared = r.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > max_bytes:
                raise BlockedURL("réponse trop volumineuse")
            body = bytearray()
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > max_bytes:
                    raise BlockedURL("réponse trop volumineuse")
            # le contenu est déjà décompressé : on retire les en-têtes qui le décriraient compressé
            kept = [(k, v) for k, v in r.headers.multi_items() if k.lower() not in ("content-encoding", "content-length",
                                                                                     "transfer-encoding")]
            return httpx.Response(r.status_code, headers=kept, content=bytes(body), request=r.request)
    raise BlockedURL("trop de redirections")
