"""OAuth2 « Continuer avec TESS » — structure et scopes."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database.models.identity import OAuthAuthorizationCode, OAuthClient, Session

from ..config import get_settings
from ..mappers import as_str, as_uuid, to_oauth_client_response
from ..schemas import (
    OAuthAuthorizeResponse,
    OAuthClientRegisterRequest,
    OAuthClientResponse,
    OAuthScopeInfo,
    OAuthScopesResponse,
    OAuthTokenRequest,
    TokenResponse,
)
from ..security import (
    create_access_token,
    generate_authorization_code,
    generate_refresh_token,
    hash_password,
    hash_token,
    refresh_token_expires_at,
    verify_password,
)
from .auth import AuthService

settings = get_settings()

TESS_OAUTH_SCOPES: list[OAuthScopeInfo] = [
    OAuthScopeInfo(scope="openid", description="Identifiant TESS unique", category="identity"),
    OAuthScopeInfo(scope="profile", description="Profil utilisateur (nom, avatar)", category="identity"),
    OAuthScopeInfo(scope="email", description="Adresse email vérifiée", category="identity"),
    OAuthScopeInfo(scope="offline_access", description="Refresh token pour accès prolongé", category="session"),
    OAuthScopeInfo(
        scope="organization.read",
        description="Lecture des organisations de l'utilisateur",
        category="organization",
    ),
    OAuthScopeInfo(
        scope="connected_accounts.read",
        description="Liste des services connectés (sans credentials)",
        category="integrations",
    ),
    OAuthScopeInfo(scope="location.share", description="Partage de localisation autorisé", category="privacy"),
    OAuthScopeInfo(scope="missions.read", description="Lecture des missions TESS", category="platform"),
    OAuthScopeInfo(scope="missions.write", description="Création de missions TESS", category="platform"),
]


class OAuthService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def list_scopes(self) -> OAuthScopesResponse:
        return OAuthScopesResponse(scopes=TESS_OAUTH_SCOPES)

    async def register_client(self, payload: OAuthClientRegisterRequest) -> OAuthClientResponse:
        client_secret: str | None = None
        secret_hash: str | None = None
        if payload.is_confidential:
            client_secret = secrets.token_urlsafe(32)
            secret_hash = hash_password(client_secret)

        client = OAuthClient(
            name=payload.name,
            redirect_uris=payload.redirect_uris,
            allowed_scopes=payload.allowed_scopes,
            is_confidential=payload.is_confidential,
            client_secret_hash=secret_hash,
            is_active=True,
        )
        self._db.add(client)
        await self._db.flush()

        return to_oauth_client_response(client, client_secret=client_secret)

    async def authorize(
        self,
        user_id: str,
        client_id: str,
        redirect_uri: str,
        scope: str,
        state: str | None = None,
    ) -> OAuthAuthorizeResponse:
        client = await self._get_client(client_id)
        if redirect_uri not in (client.redirect_uris or []):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "INVALID_REDIRECT", "message": "redirect_uri non autorisée."},
            )

        requested_scopes = [s for s in scope.split() if s]
        invalid = [s for s in requested_scopes if s not in (client.allowed_scopes or [])]
        if invalid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "INVALID_SCOPE",
                    "message": f"Scopes non autorisés: {', '.join(invalid)}",
                },
            )

        code = generate_authorization_code()
        auth_code = OAuthAuthorizationCode(
            code_hash=hash_token(code),
            client_id=client.id,
            user_id=as_uuid(user_id),
            redirect_uri=redirect_uri,
            scopes=requested_scopes,
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        self._db.add(auth_code)
        await self._db.flush()

        return OAuthAuthorizeResponse(authorization_code=code, state=state, expires_in=600)

    async def exchange_token(self, payload: OAuthTokenRequest) -> TokenResponse:
        client = await self._get_client(payload.client_id)
        if client.is_confidential:
            if not payload.client_secret or not client.client_secret_hash:
                raise HTTPException(status_code=401, detail="client_secret requis.")
            if not verify_password(payload.client_secret, client.client_secret_hash):
                raise HTTPException(status_code=401, detail="client_secret invalide.")

        if payload.grant_type == "authorization_code":
            return await self._exchange_authorization_code(payload, client)
        if payload.grant_type == "refresh_token":
            auth = AuthService(self._db)
            if not payload.refresh_token:
                raise HTTPException(status_code=400, detail="refresh_token requis.")
            return await auth.refresh(payload.refresh_token)

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "UNSUPPORTED_GRANT", "message": "grant_type non supporté."},
        )

    async def _exchange_authorization_code(
        self, payload: OAuthTokenRequest, client: OAuthClient
    ) -> TokenResponse:
        if not payload.code or not payload.redirect_uri:
            raise HTTPException(status_code=400, detail="code et redirect_uri requis.")

        code_hash = hash_token(payload.code)
        result = await self._db.execute(
            select(OAuthAuthorizationCode).where(OAuthAuthorizationCode.code_hash == code_hash)
        )
        auth_code = result.scalar_one_or_none()

        if (
            not auth_code
            or auth_code.used_at is not None
            or auth_code.expires_at < datetime.now(UTC)
            or auth_code.client_id != client.id
            or auth_code.redirect_uri != payload.redirect_uri
        ):
            raise HTTPException(status_code=401, detail="Code d'autorisation invalide.")

        auth_code.used_at = datetime.now(UTC)

        refresh_token = generate_refresh_token()
        session = Session(
            user_id=auth_code.user_id,
            token_hash=hash_token(refresh_token),
            expires_at=refresh_token_expires_at(),
        )
        self._db.add(session)
        await self._db.flush()

        access_token = create_access_token(
            user_id=as_str(auth_code.user_id) or "",
            session_id=as_str(session.id) or "",
            scopes=list(auth_code.scopes or []),
            extra_claims={"client_id": as_str(client.id), "oauth": True},
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.access_token_expire_minutes * 60,
            session_id=as_str(session.id) or "",
            user_id=as_str(auth_code.user_id) or "",
        )

    async def _get_client(self, client_id: str) -> OAuthClient:
        result = await self._db.execute(
            select(OAuthClient).where(
                OAuthClient.id == as_uuid(client_id),
                OAuthClient.is_active.is_(True),
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(status_code=404, detail="Client OAuth introuvable.")
        return client
