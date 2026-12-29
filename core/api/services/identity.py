"""Adaptateur Identity — core/identity avec repli sur stub."""

from __future__ import annotations

import logging

from fastapi import HTTPException, status
from sqlalchemy import select

from core.config import get_settings
from core.api.schemas import TokenResponse, UserContext
from core.api.stubs.identity import IdentityStub
from core.database import db_manager
from core.database.models.identity import Session
from core.identity.config import local_password_auth_allowed
from core.identity.mappers import as_uuid, is_session_active
from core.identity.oidc import BIDTokenIntrospector
from core.identity.schemas import LoginRequest as IdentityLoginRequest
from core.identity.security import create_access_token, safe_decode_access_token
from core.identity.services.auth import AuthService

logger = logging.getLogger(__name__)


class IdentityService:
    """Frontière identité — JWT/PostgreSQL si disponible, sinon stub in-memory."""

    def __init__(
        self,
        *,
        db_available: bool = False,
        oidc_introspector: BIDTokenIntrospector | None = None,
    ) -> None:
        self._stub = IdentityStub()
        self._db_available = db_available
        self._oidc_introspector = (
            oidc_introspector
            if oidc_introspector is not None
            else BIDTokenIntrospector.from_settings(get_settings().identity)
        )
        tess_settings = get_settings()
        self._local_auth_allowed = (
            self._oidc_introspector is None
            and local_password_auth_allowed(
                environment=tess_settings.platform.env,
                oidc_client_id=tess_settings.identity.oidc_client_id,
            )
        )

    @property
    def uses_real_backend(self) -> bool:
        return self._db_available

    async def login(self, email: str, password: str) -> TokenResponse:
        if self._oidc_introspector is not None:
            raise self._bid_managed_error()
        self._ensure_local_auth_available()
        if not self._db_available:
            return await self._stub.login(email, password)

        try:
            async with db_manager.session() as db:
                auth = AuthService(db)
                result = await auth.login(
                    IdentityLoginRequest(email=email, password=password)
                )
                return TokenResponse(
                    access_token=result.access_token,
                    session_id=result.session_id,
                    expires_in=result.expires_in,
                )
        except Exception:
            logger.exception("Identity login DB — repli stub")
            return await self._stub.login(email, password)

    async def logout(self, token: str) -> None:
        if self._oidc_introspector is not None:
            raise self._bid_managed_error()
        self._ensure_local_auth_available()
        if not self._db_available:
            await self._stub.logout(token)
            return

        claims = safe_decode_access_token(token)
        if not claims:
            await self._stub.logout(token)
            return

        try:
            async with db_manager.session() as db:
                auth = AuthService(db)
                await auth.logout(
                    user_id=str(claims["sub"]),
                    session_id=str(claims["sid"]),
                )
        except Exception:
            logger.exception("Identity logout DB — repli stub")
            await self._stub.logout(token)

    async def refresh(self, token: str) -> TokenResponse:
        if self._oidc_introspector is not None:
            raise self._bid_managed_error()
        self._ensure_local_auth_available()
        if not self._db_available:
            return await self._stub.refresh(token)

        claims = safe_decode_access_token(token)
        if not claims:
            return await self._stub.refresh(token)

        try:
            async with db_manager.session() as db:
                result = await db.execute(
                    select(Session).where(
                        Session.id == as_uuid(str(claims["sid"])),
                        Session.user_id == as_uuid(str(claims["sub"])),
                    )
                )
                session = result.scalar_one_or_none()
                if not session or not is_session_active(session):
                    raise ValueError("Session invalide")

                access_token = create_access_token(
                    user_id=str(claims["sub"]),
                    session_id=str(claims["sid"]),
                    device_id=claims.get("did"),
                    application_id=claims.get("aid"),
                    organization_id=claims.get("oid"),
                    roles=claims.get("roles", ["user"]),
                    scopes=claims.get("scopes", []),
                )
                from core.identity.config import get_settings

                settings = get_settings()
                return TokenResponse(
                    access_token=access_token,
                    session_id=str(claims["sid"]),
                    expires_in=settings.access_token_expire_minutes * 60,
                )
        except Exception:
            logger.exception("Identity refresh DB — repli stub")
            return await self._stub.refresh(token)

    async def validate_token(self, token: str | None) -> UserContext | None:
        if not token:
            return None

        # Once B-ID is configured, it is the sole authority. In particular,
        # local JWTs and previously issued in-memory stub tokens must not be
        # accepted as a fallback when introspection rejects or cannot reach B-ID.
        if self._oidc_introspector is not None:
            return await self._oidc_introspector.validate(token)

        if not self._local_auth_allowed:
            return None

        if not self._db_available:
            return await self._validate_degraded_token(token)

        claims = safe_decode_access_token(token)
        if not claims:
            # A transient database/auth-provider failure may have returned a
            # token from the explicitly configured in-memory degraded backend
            # during login.  Validate it through that same backend instead of
            # treating the fallback token as an invalid JWT.  IdentityStub
            # checks its own token map, so arbitrary ``tok_*`` values remain
            # rejected.
            return await self._validate_degraded_token(token)

        try:
            async with db_manager.session() as db:
                result = await db.execute(
                    select(Session).where(
                        Session.id == as_uuid(str(claims["sid"])),
                        Session.user_id == as_uuid(str(claims["sub"])),
                    )
                )
                session = result.scalar_one_or_none()
                if not session or not is_session_active(session):
                    return None

                roles = list(claims.get("roles", ["user"]))
                scopes = list(claims.get("scopes", []))
                # Un scope absent signifie aucune permission applicative, jamais
                # un accès global implicite.
                permissions = scopes

                return UserContext(
                    user_id=str(claims["sub"]),
                    session_id=str(claims["sid"]),
                    tenant_id=claims.get("tenant_id") or claims.get("oid"),
                    locale=claims.get("locale", "fr-FR"),
                    timezone=claims.get("timezone", "Africa/Lubumbashi"),
                    roles=roles,
                    permissions=permissions,
                )
        except Exception:
            logger.exception("Identity validate_token DB — repli stub")
            return await self._validate_degraded_token(token)

    async def _validate_degraded_token(self, token: str) -> UserContext | None:
        """Validate through B-ID or an explicitly development-only local stub."""
        if self._oidc_introspector is not None:
            return await self._oidc_introspector.validate(token)
        if not self._local_auth_allowed:
            return None
        local_user = await self._stub.validate_token(token)
        if local_user is not None:
            return local_user
        return None

    @staticmethod
    def _bid_managed_error() -> HTTPException:
        return HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="L'authentification est centralisée par B-ID; utiliser le flux OIDC.",
        )

    def _ensure_local_auth_available(self) -> None:
        if not self._local_auth_allowed:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="B-ID doit être configuré avant d'activer l'authentification dans cet environnement.",
            )

    async def get_user(self, user_id: str, *, access_token: str | None = None) -> dict:
        if self._oidc_introspector is not None:
            profile = (
                await self._oidc_introspector.userinfo(access_token)
                if access_token
                else None
            )
            # Do not attach claims for another subject or fall back to the
            # local stub, which fabricates a tess.local email address.
            if profile is None or profile.get("sub") != user_id:
                return {
                    "user_id": user_id,
                    "display_name": None,
                    "email": "",
                    "email_verified": None,
                }
            display_name = profile.get("name") or profile.get("preferred_username")
            return {
                "user_id": user_id,
                "email": profile.get("email") if isinstance(profile.get("email"), str) else "",
                "display_name": display_name if isinstance(display_name, str) else None,
                "created_at": None,
                "mfa_enabled": None,
                "email_verified": (
                    profile["email_verified"]
                    if isinstance(profile.get("email_verified"), bool)
                    else None
                ),
            }

        if not self._local_auth_allowed:
            return {
                "user_id": user_id,
                "display_name": None,
                "email": "",
                "email_verified": None,
            }

        if not self._db_available:
            return await self._stub.get_user(user_id)

        try:
            async with db_manager.session() as db:
                auth = AuthService(db)
                user = await auth.get_current_user(user_id)
                return {
                    "user_id": user.user_id,
                    "email": user.email,
                    "display_name": user.profile.display_name if user.profile else None,
                    "created_at": user.created_at.isoformat() if user.created_at else None,
                    "mfa_enabled": False,
                }
        except Exception:
            logger.exception("Identity get_user DB — repli stub")
            return await self._stub.get_user(user_id)

    async def health(self) -> dict:
        if self._oidc_introspector is None and not self._local_auth_allowed:
            return {
                "status": "UNAVAILABLE",
                "backend": "bid_unconfigured",
                "db_connected": self._db_available,
            }
        if not self._db_available:
            stub_h = await self._stub.health()
            return {**stub_h, "backend": "stub", "db_connected": False}

        try:
            await db_manager.health_check()
            return {
                "status": "ONLINE",
                "backend": "core/identity",
                "db_connected": True,
            }
        except Exception as exc:
            return {
                "status": "DEGRADED",
                "backend": "core/identity",
                "db_connected": False,
                "error": str(exc),
            }
