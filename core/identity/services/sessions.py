"""Gestion des sessions utilisateur."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database.models.identity import Session

from ..mappers import as_uuid, is_session_active, to_session_response
from ..schemas import SessionResponse


class SessionService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_active_sessions(self, user_id: str) -> list[SessionResponse]:
        result = await self._db.execute(
            select(Session)
            .where(Session.user_id == as_uuid(user_id))
            .order_by(Session.updated_at.desc())
        )
        sessions = [s for s in result.scalars().all() if is_session_active(s)]
        return [to_session_response(s) for s in sessions]

    async def get_session(self, session_id: str) -> Session | None:
        result = await self._db.execute(select(Session).where(Session.id == as_uuid(session_id)))
        return result.scalar_one_or_none()

    async def revoke_session(self, session_id: str, user_id: str) -> bool:
        now = datetime.now(UTC)
        result = await self._db.execute(
            update(Session)
            .where(
                Session.id == as_uuid(session_id),
                Session.user_id == as_uuid(user_id),
                Session.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        return result.rowcount > 0

    async def revoke_all_sessions(self, user_id: str, except_session_id: str | None = None) -> int:
        now = datetime.now(UTC)
        query = (
            update(Session)
            .where(Session.user_id == as_uuid(user_id), Session.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        if except_session_id:
            query = query.where(Session.id != as_uuid(except_session_id))
        result = await self._db.execute(query)
        return result.rowcount

    async def touch_session(self, session_id: str) -> None:
        await self._db.execute(
            update(Session)
            .where(Session.id == as_uuid(session_id))
            .values(updated_at=datetime.now(UTC))
        )
