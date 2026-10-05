"""JWT, hachage des mots de passe et tokens — aucun secret en clair."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
from jose import JWTError, jwt

from .config import get_settings

settings = get_settings()

def hash_password(password: str) -> str:
    # Appel direct à bcrypt : passlib 1.7.x initialise son backend avec un
    # vecteur de test >72 octets et casse avec les versions récentes de bcrypt.
    # Le format produit reste le bcrypt ``$2b$...`` compatible avec les hashes
    # déjà présents en base.
    encoded = password.encode("utf-8")
    if len(encoded) > 72:
        raise ValueError("Le mot de passe ne peut pas dépasser 72 octets")
    return bcrypt.hashpw(
        encoded,
        bcrypt.gensalt(rounds=settings.bcrypt_rounds),
    ).decode("ascii")


def verify_password(plain: str, hashed: str) -> bool:
    encoded = plain.encode("utf-8")
    if len(encoded) > 72 or not hashed:
        return False
    try:
        return bcrypt.checkpw(encoded, hashed.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def generate_authorization_code() -> str:
    return secrets.token_urlsafe(32)


def create_access_token(
    *,
    user_id: str,
    session_id: str,
    device_id: str | None = None,
    application_id: str | None = None,
    organization_id: str | None = None,
    roles: list[str] | None = None,
    scopes: list[str] | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(UTC)
    expire = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload: dict[str, Any] = {
        "sub": user_id,
        "sid": session_id,
        "iss": settings.issuer,
        "aud": settings.audience,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access",
    }
    if device_id:
        payload["did"] = device_id
    if application_id:
        payload["aid"] = application_id
    if organization_id:
        payload["oid"] = organization_id
        # Alias explicite utilisé par les politiques RLS PostgreSQL.
        payload["tenant_id"] = organization_id
    if roles:
        payload["roles"] = roles
    if scopes:
        payload["scopes"] = scopes
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        audience=settings.audience,
        issuer=settings.issuer,
    )


def safe_decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        return decode_access_token(token)
    except JWTError:
        return None


def refresh_token_expires_at() -> datetime:
    return datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)
