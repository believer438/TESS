"""Dépendances FastAPI partagées par l'API Gateway."""

from __future__ import annotations

from typing import Annotated
from uuid import uuid4

from fastapi import Depends, HTTPException, Request, status

from core.api.config import get_settings
from core.api.schemas import TraceContext, UserContext
from core.security.defaults import phase0_stub_permissions


async def get_current_user(request: Request) -> UserContext:
    user = getattr(request.state, "user", None)
    if isinstance(user, UserContext):
        return user

    settings = get_settings()
    if settings.auth_dev_bypass:
        session_id = request.headers.get("X-Session-Id", f"sess_{uuid4().hex[:12]}")
        return UserContext(
            user_id=request.headers.get("X-User-Id", "usr_dev"),
            session_id=session_id,
            permissions=phase0_stub_permissions(),
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentification requise",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_chat_user(request: Request) -> UserContext:
    """Return the authenticated user or a restricted, non-persistent guest.

    Conversation itself is public, but guest requests must never inherit user
    permissions or become eligible for authenticated operations.  The chat
    route decides whether durable user history may be read/written.
    """
    user = getattr(request.state, "user", None)
    if isinstance(user, UserContext):
        return user

    session_id = request.headers.get("X-Session-Id", f"guest_{uuid4().hex[:12]}")
    return UserContext(
        user_id=f"guest_{session_id}",
        session_id=session_id,
        roles=["guest"],
        permissions=[],
    )


UserDep = Annotated[UserContext, Depends(get_current_user)]
ChatUserDep = Annotated[UserContext, Depends(get_chat_user)]


def get_trace_context(
    *,
    x_request_id: str | None = None,
    x_correlation_id: str | None = None,
) -> TraceContext:
    return TraceContext(
        request_id=x_request_id or f"req_{uuid4().hex[:12]}",
        correlation_id=x_correlation_id or f"corr_{uuid4().hex[:12]}",
    )


def get_trace_from_request(request: Request) -> TraceContext:
    return get_trace_context(
        x_request_id=request.headers.get("X-Request-Id"),
        x_correlation_id=request.headers.get("X-Correlation-Id"),
    )


TraceDep = Annotated[TraceContext, Depends(get_trace_from_request)]

__all__ = [
    "ChatUserDep",
    "TraceDep",
    "UserDep",
    "get_chat_user",
    "get_current_user",
    "get_trace_context",
]
