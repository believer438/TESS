"""Dépendances FastAPI — authentification et contexte."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database.models.identity import Session

from .context import TessIdentityContext
from .database import get_db
from .mappers import as_uuid, is_session_active
from .security import safe_decode_access_token
from .services.auth import AuthService

bearer_scheme = HTTPBearer(auto_error=False)

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_optional_bearer(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> str | None:
    if credentials is None:
        return None
    return credentials.credentials


async def get_current_claims(
    token: Annotated[str | None, Depends(get_optional_bearer)],
) -> dict:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": "Token d'accès requis."},
        )
    claims = safe_decode_access_token(token)
    if not claims:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN", "message": "Token d'accès invalide ou expiré."},
        )
    return claims


async def get_active_session(
    claims: Annotated[dict, Depends(get_current_claims)],
    db: DbSession,
) -> Session:
    session_id = claims.get("sid")
    user_id = claims.get("sub")
    if not session_id or not user_id:
        raise HTTPException(status_code=401, detail="Token incomplet.")

    result = await db.execute(
        select(Session).where(
            Session.id == as_uuid(str(session_id)),
            Session.user_id == as_uuid(str(user_id)),
        )
    )
    session = result.scalar_one_or_none()
    if not session or not is_session_active(session):
        raise HTTPException(status_code=401, detail="Session invalide ou expirée.")
    return session


async def get_current_user_id(claims: Annotated[dict, Depends(get_current_claims)]) -> str:
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Token invalide.")
    return str(user_id)


CurrentUserId = Annotated[str, Depends(get_current_user_id)]
ActiveSession = Annotated[Session, Depends(get_active_session)]


async def get_identity_context(
    claims: Annotated[dict, Depends(get_current_claims)],
    session: ActiveSession,
    db: DbSession,
    x_organization_id: Annotated[str | None, Header()] = None,
) -> TessIdentityContext:
    auth = AuthService(db)
    organization_id = x_organization_id or claims.get("oid")
    return await auth.build_identity_context(
        user_id=str(claims["sub"]),
        session_id=str(session.id),
        device_id=claims.get("did"),
        application_id=claims.get("aid"),
        organization_id=str(organization_id) if organization_id else None,
    )


IdentityContext = Annotated[TessIdentityContext, Depends(get_identity_context)]
