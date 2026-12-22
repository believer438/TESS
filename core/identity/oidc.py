"""Validation serveur des access tokens OIDC B-ID par introspection RFC 7662."""

from __future__ import annotations

import hashlib
import logging
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from core.api.schemas import UserContext
from core.config.settings import IdentitySettings

logger = logging.getLogger(__name__)

_IDENTITY_ONLY_SCOPES = frozenset({"openid", "profile", "email"})


class BIDTokenIntrospector:
    """Valide un access token opaque auprès de B-ID.

    La validation est fail-closed : le endpoint doit confirmer `active`,
    l'issuer, l'audience attendue, le sujet et une expiration valide. Les rôles
    et scopes utilisés ensuite proviennent exclusivement de la réponse serveur
    B-ID; aucune permission n'est ajoutée localement.
    """

    def __init__(
        self,
        *,
        issuer: str,
        introspection_url: str,
        audience: str,
        client_id: str,
        client_secret: str,
        timeout_seconds: float = 5.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if audience != "b-id":
            raise ValueError("L'audience des access tokens B-ID doit être `b-id`.")
        for name, url in (("issuer", issuer), ("introspection", introspection_url)):
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname:
                raise ValueError(f"L'URL OIDC {name} doit utiliser HTTPS et un hôte valide.")
            if parsed.username is not None or parsed.password is not None:
                raise ValueError(f"L'URL OIDC {name} ne doit contenir aucun identifiant.")
        self.issuer = issuer
        self.introspection_url = introspection_url
        self.audience = audience
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout_seconds = timeout_seconds
        self._client = client

    @classmethod
    def from_settings(cls, settings: IdentitySettings) -> "BIDTokenIntrospector | None":
        values = (
            settings.oidc_issuer,
            settings.oidc_introspection_url,
            settings.oidc_audience,
            settings.oidc_client_id,
            settings.oidc_client_secret,
        )
        # The example file may document the public issuer/endpoint while the
        # confidential client is not provisioned yet. That alone stays off.
        if not any((settings.oidc_audience, settings.oidc_client_id, settings.oidc_client_secret)):
            return None
        if not all(values):
            raise ValueError(
                "La validation B-ID exige issuer, endpoint d'introspection, audience, "
                "client ID et secret serveur."
            )
        return cls(
            issuer=settings.oidc_issuer,
            introspection_url=settings.oidc_introspection_url,
            audience=settings.oidc_audience,
            client_id=settings.oidc_client_id,
            client_secret=settings.oidc_client_secret,
            timeout_seconds=settings.oidc_timeout_seconds,
        )

    async def validate(self, token: str) -> UserContext | None:
        if not token.strip():
            return None
        try:
            payload = await self._introspect(token)
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            # Never log the bearer token or the confidential client secret.
            logger.warning("B-ID token introspection indisponible (%s)", type(exc).__name__)
            return None
        return self._user_context(payload, token=token) if payload is not None else None

    async def userinfo(self, token: str) -> dict[str, Any] | None:
        """Read optional profile claims from the provider using the same token."""
        if not token.strip():
            return None
        request = self._client or httpx.AsyncClient(timeout=self.timeout_seconds)
        close_client = self._client is None
        try:
            response = await request.get(
                f"{self.issuer.rstrip('/')}/oauth/userinfo",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            # Never log the bearer token or profile claims.
            logger.warning("B-ID UserInfo indisponible (%s)", type(exc).__name__)
            return None
        finally:
            if close_client:
                await request.aclose()
        return payload if isinstance(payload, dict) else None

    async def _introspect(self, token: str) -> dict[str, Any] | None:
        request = self._client or httpx.AsyncClient(timeout=self.timeout_seconds)
        close_client = self._client is None
        try:
            response = await request.post(
                self.introspection_url,
                data={"token": token, "token_type_hint": "access_token"},
                auth=(self.client_id, self.client_secret),
                headers={"Accept": "application/json"},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        finally:
            if close_client:
                await request.aclose()
        if not isinstance(payload, dict):
            return None
        return payload

    def _user_context(self, payload: dict[str, Any], *, token: str) -> UserContext | None:
        if payload.get("active") is not True:
            return None
        if payload.get("iss") != self.issuer:
            return None
        # B-ID validates the JWT audience ("b-id") before returning an active
        # introspection response, but its RFC 7662 response omits `aud`. Bind
        # the response to this confidential client instead. Other providers
        # may include `aud`; when present, it must match our configured value.
        client_id = payload.get("client_id")
        if client_id != self.client_id:
            return None
        response_audience = payload.get("aud")
        if response_audience is not None and self.audience not in self._string_values(response_audience):
            return None

        user_id = payload.get("sub")
        expires_at = payload.get("exp")
        if not isinstance(user_id, str) or not user_id.strip():
            return None
        if isinstance(expires_at, bool) or not isinstance(expires_at, (int, float)):
            return None
        if expires_at <= time.time():
            return None

        scopes = self._scope_values(payload.get("scope", payload.get("scp")))
        # Standard OIDC scopes describe identity claims; they are not
        # application permissions. Only application-specific scopes may flow
        # into the permission checks used by TESS tools and APIs.
        permissions = [scope for scope in scopes if scope not in _IDENTITY_ONLY_SCOPES]
        roles = self._scope_values(payload.get("roles")) or ["user"]
        session_id = payload.get("sid") or payload.get("jti")
        if not isinstance(session_id, str) or not session_id.strip():
            # Avoid storing the bearer token as an identifier while keeping a
            # stable per-token session when the provider omits sid and jti.
            token_fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
            session_id = f"bid_{token_fingerprint}"

        return UserContext(
            user_id=user_id,
            session_id=session_id,
            tenant_id=self._first_string(payload.get("tenant_id"), payload.get("oid")),
            locale=str(payload.get("locale") or "fr-FR"),
            timezone=str(payload.get("zoneinfo") or "Africa/Lubumbashi"),
            roles=roles,
            permissions=permissions,
        )

    @staticmethod
    def _string_values(value: Any) -> set[str]:
        if isinstance(value, str):
            return {value}
        if isinstance(value, (list, tuple, set)):
            return {item for item in value if isinstance(item, str)}
        return set()

    @classmethod
    def _scope_values(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            return list(dict.fromkeys(value.split()))
        return list(dict.fromkeys(cls._string_values(value)))

    @staticmethod
    def _first_string(*values: Any) -> str | None:
        return next((value for value in values if isinstance(value, str) and value), None)


__all__ = ["BIDTokenIntrospector"]
