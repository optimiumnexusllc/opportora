"""Authentification : sessions web, jetons d'accès et de rafraîchissement (mobile), 2FA, réinitialisation."""
from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import RefreshToken, RevokedSession, User
from .security import hash_password, verify_password  # noqa: F401  (réexportés)

ALGO = "HS256"
ISSUER = "opportora"


def session_cookie_name() -> str:
    # Préfixe __Host- en HTTPS : cookie lié au domaine exact, impossible à poser depuis un sous-domaine
    return "__Host-opp_session" if get_settings().base_url.startswith("https") else "opp_session"


def _encode(payload: dict, minutes: int) -> str:
    now = datetime.now(UTC)
    payload |= {"iat": now, "exp": now + timedelta(minutes=minutes), "iss": ISSUER, "jti": secrets.token_hex(8)}
    return jwt.encode(payload, get_settings().secret_key, algorithm=ALGO)


def _decode(token: str, typ: str) -> dict:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGO], issuer=ISSUER,
                             options={"require": ["exp", "iat", "iss", "sub"]})
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "Session expirée / session expired") from exc
    if payload.get("typ") != typ:
        raise HTTPException(401, "Jeton invalide / invalid token")
    return payload


def create_session_token(user: User) -> str:
    return _encode({"sub": str(user.id), "typ": "session", "tv": user.token_version}, get_settings().session_hours * 60)


def create_access_token(user: User) -> str:
    return _encode({"sub": str(user.id), "typ": "access", "tv": user.token_version}, get_settings().access_minutes)


# compatibilité : les tests et l'API historique utilisent create_token
create_token = create_session_token


def create_pending_2fa_token(user: User) -> str:
    """Étape intermédiaire de connexion : mot de passe vérifié, code 2FA attendu (5 minutes)."""
    return _encode({"sub": str(user.id), "typ": "2fa", "tv": user.token_version}, 5)


def create_reset_token(user: User) -> str:
    # lié à l'empreinte du mot de passe actuel : le lien devient inutilisable une fois le mot de passe changé
    fp = hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]
    return _encode({"sub": str(user.id), "typ": "reset", "fp": fp}, 30)


def user_from_token(db: Session, token: str, typ: str) -> User:
    payload = _decode(token, typ)
    if typ == "session" and db.get(RevokedSession, str(payload.get("jti", ""))):
        raise HTTPException(401, "Session fermée / session closed")
    user = db.get(User, int(payload["sub"]))
    if not user:
        raise HTTPException(401, "Utilisateur inconnu / unknown user")
    if typ == "reset":
        if payload.get("fp") != hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]:
            raise HTTPException(400, "Lien déjà utilisé ou expiré / link already used or expired")
    elif payload.get("tv") != user.token_version:
        raise HTTPException(401, "Session révoquée / session revoked")
    if user.company and user.company.suspended:
        raise HTTPException(403, "Compte suspendu / account suspended")
    return user


def current_user(request: Request, db: Session = Depends(get_db), authorization: str | None = Header(default=None)) -> User:
    bearer = (authorization or "").removeprefix("Bearer ").strip()
    if bearer:
        # jeton mobile (access) ou jeton de session utilisé par l'API historique
        try:
            return user_from_token(db, bearer, "access")
        except HTTPException:
            return user_from_token(db, bearer, "session")
    cookie = request.cookies.get(session_cookie_name())
    if not cookie:
        raise HTTPException(401, "Non authentifié / not authenticated")
    # Défense en profondeur contre le CSRF : l'API n'accepte le cookie de session qu'en lecture.
    # Les modifications passent par les formulaires du portail (jeton CSRF) ou par un jeton Bearer.
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        raise HTTPException(401, "Utilisez un jeton Bearer pour modifier via l'API / Bearer token required")
    return user_from_token(db, cookie, "session")


def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Réservé à l'administrateur / admin only")
    s = get_settings()
    if s.admin_require_2fa and s.environment == "production" and not user.totp_enabled:
        raise HTTPException(403, "Activez la double authentification pour administrer / enable 2FA first")
    return user


# ---------------------------------------------------------------- rafraîchissement ---
def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_refresh_token(db: Session, user: User, family: str | None = None, device: str = "") -> str:
    token = secrets.token_urlsafe(48)
    db.add(RefreshToken(user_id=user.id, token_hash=_h(token), family=family or secrets.token_hex(16),
                        expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_days), device=device[:200]))
    db.commit()
    return token


def rotate_refresh_token(db: Session, token: str) -> tuple[User, str]:
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == _h(token)))
    if not rt or rt.revoked:
        raise HTTPException(401, "Jeton invalide / invalid token")
    if rt.used_at is not None:  # réutilisation : jeton probablement volé → toute la famille est révoquée
        db.execute(update(RefreshToken).where(RefreshToken.family == rt.family).values(revoked=True))
        db.commit()
        raise HTTPException(401, "Jeton déjà utilisé : sessions révoquées / token reuse detected")
    if rt.expires_at.replace(tzinfo=rt.expires_at.tzinfo or UTC) < datetime.now(UTC):
        raise HTTPException(401, "Jeton expiré / token expired")
    user = db.get(User, rt.user_id)
    if not user or (user.company and user.company.suspended):
        raise HTTPException(401, "Compte indisponible / account unavailable")
    rt.used_at = datetime.now(UTC)
    db.commit()
    return user, issue_refresh_token(db, user, rt.family, rt.device)


def revoke_refresh_token(db: Session, token: str) -> None:
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == _h(token)))
    if rt:
        db.execute(update(RefreshToken).where(RefreshToken.family == rt.family).values(revoked=True))
        db.commit()


def revoke_session_token(db: Session, token: str) -> None:
    """Ferme une session web précise (déconnexion). Purge au passage les révocations expirées."""
    try:
        payload = _decode(token, "session")
    except HTTPException:
        return  # cookie déjà expiré ou invalide : rien à révoquer
    now = datetime.now(UTC)
    db.execute(delete(RevokedSession).where(RevokedSession.expires_at < now))
    jti = str(payload.get("jti", ""))
    if jti and not db.get(RevokedSession, jti):
        db.add(RevokedSession(jti=jti, expires_at=datetime.fromtimestamp(payload["exp"], UTC)))
    db.commit()


def revoke_all_sessions(db: Session, user: User) -> None:
    user.token_version += 1
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id).values(revoked=True))
    db.commit()
