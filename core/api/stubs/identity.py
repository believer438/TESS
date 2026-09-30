"""Stub Identity Service — authentification et sessions."""

from datetime import UTC, datetime
from uuid import uuid4

from core.api.schemas import TokenResponse, UserContext
from core.security.defaults import phase0_stub_permissions


class IdentityStub:
    """Frontière provider-neutral pour identité (Phase 0 — in-memory)."""

    def __init__(self) -> None:
        self._sessions: dict[str, UserContext] = {}
        self._tokens: dict[str, str] = {}

    async def login(self, email: str, password: str) -> TokenResponse:
        session_id = f"sess_{uuid4().hex[:12]}"
        user_id = f"usr_{email.split('@')[0]}"
        token = f"tok_{uuid4().hex}"

        self._sessions[session_id] = UserContext(
            user_id=user_id,
            session_id=session_id,
            roles=["user"],
            permissions=phase0_stub_permissions(),
        )
        self._tokens[token] = session_id

        return TokenResponse(
            access_token=token,
            session_id=session_id,
            expires_in=3600,
        )

    async def logout(self, token: str) -> None:
        session_id = self._tokens.pop(token, None)
        if session_id:
            self._sessions.pop(session_id, None)

    async def refresh(self, token: str) -> TokenResponse:
        session_id = self._tokens.get(token)
        if not session_id:
            raise ValueError("Token invalide")

        new_token = f"tok_{uuid4().hex}"
        self._tokens.pop(token, None)
        self._tokens[new_token] = session_id

        return TokenResponse(
            access_token=new_token,
            session_id=session_id,
            expires_in=3600,
        )

    async def validate_token(self, token: str | None) -> UserContext | None:
        if not token:
            return None
        session_id = self._tokens.get(token)
        if not session_id:
            return None
        return self._sessions.get(session_id)

    async def get_user(self, user_id: str) -> dict:
        return {
            "user_id": user_id,
            "email": f"{user_id.replace('usr_', '')}@tess.local",
            "created_at": datetime.now(UTC).isoformat(),
            "mfa_enabled": False,
        }

    async def health(self) -> dict:
        return {
            "status": "ONLINE",
            "sessions_active": len(self._sessions),
        }
