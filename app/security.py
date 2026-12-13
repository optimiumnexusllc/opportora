"""Briques de sécurité : mots de passe, chiffrement, double authentification, limitation de débit,
protection CSRF, adresse IP du client, journal d'audit et en-têtes HTTP."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware

from .config import get_settings

log = logging.getLogger("opportora.security")

# ------------------------------------------------------------------ mots de passe ---
PBKDF2_ITERATIONS = 600_000  # recommandation OWASP pour PBKDF2-HMAC-SHA256
COMMON_PASSWORDS = {
    "password", "password1", "password123", "motdepasse", "motdepasse1", "azerty123", "qwerty123", "123456789",
    "1234567890", "12345678910", "iloveyou", "admin123", "welcome1", "bienvenue", "opportora", "abidjan2026",
}


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    parts = (stored or "").split("$")
    if len(parts) == 3:  # ancien format sans nombre d'itérations
        _, salt, digest = parts
        iterations = 310_000
    elif len(parts) == 4:
        _, it, salt, digest = parts
        iterations = int(it)
    else:
        return False
    test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), iterations)
    return hmac.compare_digest(test.hex(), digest)


def needs_rehash(stored: str) -> bool:
    parts = (stored or "").split("$")
    return len(parts) != 4 or int(parts[1]) < PBKDF2_ITERATIONS


def password_problem(password: str, email: str = "") -> str | None:
    """Renvoie la raison du refus, ou None si le mot de passe est acceptable."""
    s = get_settings()
    if len(password) < s.password_min_length:
        return f"Mot de passe : {s.password_min_length} caractères minimum / at least {s.password_min_length} characters"
    if len(password) > 256:
        return "Mot de passe trop long / password too long"
    low = password.lower()
    if low in COMMON_PASSWORDS or (email and email.split("@")[0].lower() in low and len(email.split("@")[0]) > 3):
        return "Mot de passe trop facile à deviner / password too easy to guess"
    if len(set(password)) < 5:
        return "Mot de passe trop répétitif / password too repetitive"
    return None


# ------------------------------------------------------------ chiffrement des secrets ---
def _fernet() -> Fernet:
    key = hashlib.sha256(("opportora-fernet:" + get_settings().secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def _file_fernet() -> Fernet:
    key = hashlib.sha256(("opportora-coffre-fort:" + get_settings().secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_bytes(data: bytes) -> bytes:
    """Chiffrement des documents du coffre-fort (clé distincte de celle des secrets)."""
    return _file_fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    return _file_fernet().decrypt(token)


# ---------------------------------------------------------- double authentification ---
def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, email: str, issuer: str | None = None) -> str:
    """Lien d'enrôlement de l'application d'authentification, au nom de la marque du client."""
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer or get_settings().app_name)


def verify_totp(secret: str, code: str) -> bool:
    code = (code or "").replace(" ", "")
    if not secret or not code.isdigit() or len(code) != 6:
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def qr_svg(data: str) -> str:
    """QR code en SVG (data URI) pour l'application d'authentification, sans service externe."""
    import segno

    return segno.make(data, error="m").svg_data_uri(scale=5)


# ------------------------------------------------------------ limitation de débit ---
class RateLimiter:
    """Fenêtre glissante. Redis si configuré (partagé entre processus), mémoire sinon (développement, tests)."""

    def __init__(self):
        self._mem: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_purge = time.time()
        self._redis = None
        url = get_settings().redis_url
        if url:
            try:
                import redis

                self._redis = redis.Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
                self._redis.ping()
            except Exception:  # noqa: BLE001 - Redis indisponible : on retombe sur la mémoire
                log.warning("Redis injoignable : limitation de débit en mémoire")
                self._redis = None

    def hit(self, key: str, limit: int, window: int) -> bool:
        """Enregistre un essai. Renvoie False si la limite est dépassée."""
        now = time.time()
        if self._redis is not None:
            try:
                k = f"rl:{key}"
                pipe = self._redis.pipeline()
                pipe.zremrangebyscore(k, 0, now - window)
                pipe.zadd(k, {f"{now}:{secrets.token_hex(4)}": now})
                pipe.zcard(k)
                pipe.expire(k, window)
                count = pipe.execute()[2]
                return count <= limit
            except Exception:  # noqa: BLE001
                log.warning("Redis en erreur : limitation de débit en mémoire")
        with self._lock:
            if now - self._last_purge > 600:
                self._purge(now)
            q = self._mem[key]
            while q and q[0] <= now - window:
                q.popleft()
            q.append(now)
            return len(q) <= limit

    MAX_WINDOW = 24 * 3600  # aucune fenêtre de limitation ne dépasse une journée

    def _purge(self, now: float) -> None:
        """Supprime les clés inactives : la mémoire ne grossit pas avec le nombre d'adresses IP vues."""
        stale = [k for k, q in self._mem.items() if not q or q[-1] <= now - self.MAX_WINDOW]
        for k in stale:
            del self._mem[k]
        self._last_purge = now

    def count(self, key: str, window: int) -> int:
        now = time.time()
        if self._redis is not None:
            try:
                return int(self._redis.zcount(f"rl:{key}", now - window, now))
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            return sum(1 for t in self._mem.get(key, ()) if t > now - window)

    def reset(self, key: str) -> None:
        if self._redis is not None:
            try:
                self._redis.delete(f"rl:{key}")
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            self._mem.pop(key, None)


_limiter: RateLimiter | None = None


def limiter() -> RateLimiter:
    global _limiter
    if _limiter is None:
        _limiter = RateLimiter()
    return _limiter


def rate_limit(request: Request, bucket: str, limit: int, window: int) -> None:
    if not limiter().hit(f"{bucket}:{client_ip(request)}", limit, window):
        raise HTTPException(429, "Trop de requêtes, réessayez plus tard / too many requests")


# --------------------------------------------------------------------- adresse IP ---
def client_ip(request: Request) -> str:
    """IP réelle : la dernière adresse ajoutée par notre proxy (Caddy) dans X-Forwarded-For."""
    hops = get_settings().trusted_proxy_hops
    xff = request.headers.get("x-forwarded-for", "")
    if hops and xff:
        chain = [p.strip() for p in xff.split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops][:64]
    return (request.client.host if request.client else "")[:64]


# --------------------------------------------------------------------------- CSRF ---
def csrf_cookie_name() -> str:
    # Préfixe __Host- en HTTPS : le cookie ne peut pas être posé ou écrasé depuis un sous-domaine
    return "__Host-opp_csrf" if get_settings().base_url.startswith("https") else "opp_csrf"


def csrf_token(request: Request) -> str:
    """Jeton à placer dans chaque formulaire (double soumission : cookie + champ caché)."""
    token = getattr(request.state, "csrf", None) or request.cookies.get(csrf_cookie_name())
    if not token:
        token = secrets.token_urlsafe(32)
    request.state.csrf = token
    return token


async def csrf_protect(request: Request) -> None:
    """Dépendance FastAPI pour les formulaires web (méthode POST authentifiée par cookie)."""
    cookie = request.cookies.get(csrf_cookie_name(), "")
    form = await request.form()
    sent = str(form.get("csrf_token", "")) or request.headers.get("x-csrf-token", "")
    if not cookie or not sent or not hmac.compare_digest(cookie, sent):
        raise HTTPException(403, "Jeton de sécurité invalide, rechargez la page / invalid CSRF token")


# ------------------------------------------------------------------ en-têtes HTTP ---
PAYMENT_ORIGINS = "https://checkout.cinetpay.com https://checkout.paystack.com https://checkout.stripe.com"
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
    f"form-action 'self' {PAYMENT_ORIGINS}; upgrade-insecure-requests"
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        h = response.headers
        h.setdefault("Content-Security-Policy", CSP)
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        h.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if get_settings().environment == "production":
            h.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains; preload")
        if request.url.path.startswith(("/app", "/admin", "/api")):
            h.setdefault("Cache-Control", "no-store")
        # cookie CSRF posé dès qu'un formulaire a été rendu
        token = getattr(request.state, "csrf", None)
        if token and request.cookies.get(csrf_cookie_name()) != token:
            response.set_cookie(csrf_cookie_name(), token, path="/", httponly=True, samesite="strict", max_age=12 * 3600,
                                secure=get_settings().base_url.startswith("https"))
        return response


# ------------------------------------------------------------------ journal d'audit ---
def audit(db, action: str, request: Request | None = None, user=None, target: str = "", **detail) -> None:
    """Écrit une ligne d'audit. Ne doit jamais faire échouer l'action auditée."""
    from .models import AuditLog

    try:
        db.add(AuditLog(action=action, user_id=getattr(user, "id", None), company_id=getattr(user, "company_id", None),
                        ip=client_ip(request) if request else "", target=str(target)[:200],
                        detail={k: (v if isinstance(v, (int, float, bool)) or v is None else str(v)[:300])
                                for k, v in detail.items()}))
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("audit %s", action)
