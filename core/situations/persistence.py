"""PostgreSQL persistence for Situation State."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from core.database.connection import DatabaseManager


class PostgresSituationStateStore:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def save(self, state: Any) -> None:
        payload = state.model_dump(mode="json")
        async with self._db.session() as session:
            await session.execute(
                text(
                    """INSERT INTO core.situation_states
                    (situation_id, case_id, user_id, session_id, status, payload, created_at, updated_at)
                    VALUES (:situation_id, :case_id, :user_id, :session_id, :status,
                            CAST(:payload AS jsonb), CAST(:created_at AS timestamptz), CAST(:updated_at AS timestamptz))
                    ON CONFLICT (situation_id) DO UPDATE SET
                      case_id = EXCLUDED.case_id, user_id = EXCLUDED.user_id,
                      session_id = EXCLUDED.session_id, status = EXCLUDED.status,
                      payload = EXCLUDED.payload, updated_at = EXCLUDED.updated_at"""
                ),
                {
                    "situation_id": state.situation_id,
                    "case_id": state.case_id,
                    "user_id": state.user_id,
                    "session_id": state.session_id,
                    "status": state.status,
                    "payload": json.dumps(payload, ensure_ascii=False),
                    "created_at": state.created_at,
                    "updated_at": state.updated_at,
                },
            )

    async def get(self, situation_id: str, user_id: str):
        from core.situations.service import SituationState

        async with self._db.session() as session:
            result = await session.execute(
                text("SELECT payload FROM core.situation_states WHERE situation_id = :id AND user_id = :user_id"),
                {"id": situation_id, "user_id": user_id},
            )
            payload = result.scalar_one_or_none()
        return SituationState.model_validate(payload) if payload else None

    async def get_for_case(self, case_id: str, user_id: str):
        from core.situations.service import SituationState

        async with self._db.session() as session:
            result = await session.execute(
                text("""SELECT payload FROM core.situation_states
                        WHERE case_id = :case_id AND user_id = :user_id
                        ORDER BY updated_at DESC LIMIT 1"""),
                {"case_id": case_id, "user_id": user_id},
            )
            payload = result.scalar_one_or_none()
        return SituationState.model_validate(payload) if payload else None

    async def list_for_user(self, user_id: str):
        from core.situations.service import SituationState

        async with self._db.session() as session:
            result = await session.execute(
                text("""SELECT payload FROM core.situation_states
                        WHERE user_id = :user_id
                        ORDER BY updated_at DESC"""),
                {"user_id": user_id},
            )
            payloads = result.scalars().all()
        return [SituationState.model_validate(payload) for payload in payloads]


__all__ = ["PostgresSituationStateStore"]
