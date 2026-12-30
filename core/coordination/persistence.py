"""Store PostgreSQL des plans de coordination et réponses acteurs."""

from __future__ import annotations

import json
from sqlalchemy import text

from core.coordination.service import CoordinationRequest
from core.database.connection import DatabaseManager


class PostgresCoordinationStore:
    def __init__(self, database: DatabaseManager) -> None:
        self.database = database

    async def save(self, request: CoordinationRequest) -> None:
        async with self.database.session() as session:
            await session.execute(text("""INSERT INTO core.coordination_requests (request_id,user_id,case_id,status,payload,created_at,updated_at)
                VALUES (:id,:user,:case_id,:status,CAST(:payload AS jsonb),:created,:updated)
                ON CONFLICT (request_id) DO UPDATE SET status=EXCLUDED.status,payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at"""), {
                "id": request.request_id, "user": request.user_id, "case_id": request.case_id,
                "status": request.status.value, "payload": json.dumps(request.model_dump(mode="json")),
                "created": request.created_at, "updated": request.updated_at,
            })

    async def claim_dispatch(self, request: CoordinationRequest) -> bool:
        """Atomically reserve a coordination dispatch before external I/O."""
        async with self.database.session() as session:
            result = await session.execute(text("""UPDATE core.coordination_requests
                SET status=:status, payload=CAST(:payload AS jsonb), updated_at=:updated
                WHERE request_id=:id AND user_id=:user
                  AND status IN ('PLANNED', 'WAITING_CONFIRMATION', 'UNAVAILABLE')
                RETURNING request_id"""), {
                "id": request.request_id,
                "user": request.user_id,
                "status": request.status.value,
                "payload": json.dumps(request.model_dump(mode="json")),
                "updated": request.updated_at,
            })
            return result.scalar_one_or_none() is not None

    async def get(self, request_id: str, user_id: str) -> CoordinationRequest | None:
        async with self.database.session() as session:
            result = await session.execute(text("SELECT payload FROM core.coordination_requests WHERE request_id=:id AND user_id=:user"), {"id": request_id, "user": user_id})
            payload = result.scalar_one_or_none()
        return CoordinationRequest.model_validate(payload) if payload else None

    async def get_any(self, request_id: str) -> CoordinationRequest | None:
        async with self.database.session() as session:
            result = await session.execute(text("SELECT payload FROM core.coordination_requests WHERE request_id=:id"), {"id": request_id})
            payload = result.scalar_one_or_none()
        return CoordinationRequest.model_validate(payload) if payload else None

    async def list_for_user(self, user_id: str) -> list[CoordinationRequest]:
        async with self.database.session() as session:
            result = await session.execute(text("SELECT payload FROM core.coordination_requests WHERE user_id=:user ORDER BY updated_at DESC"), {"user": user_id})
            return [CoordinationRequest.model_validate(payload) for payload in result.scalars().all()]


__all__ = ["PostgresCoordinationStore"]
