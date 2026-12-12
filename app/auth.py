from __future__ import annotations

import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Cookie, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import User

ALGO = "HS256"


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"pbkdf2${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 310_000)
    return hmac.compare_digest(test.hex(), digest)


def create_token(user: User, days: int = 7) -> str:
    payload = {"sub": str(user.id), "cid": user.company_id, "exp": datetime.now(UTC) + timedelta(days=days)}
    return jwt.encode(payload, get_settings().secret_key, algorithm=ALGO)


def current_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    sika_session: str | None = Cookie(default=None),
) -> User:
    token = (authorization or "").removeprefix("Bearer ").strip() or sika_session
    if not token:
        raise HTTPException(401, "Non authentifié")
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGO])
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "Session expirée") from exc
    user = db.get(User, int(payload["sub"]))
    if not user:
        raise HTTPException(401, "Utilisateur inconnu")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Réservé à l'administrateur")
    return user
