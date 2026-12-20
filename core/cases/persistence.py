"""PostgreSQL persistence for conversation cases."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from core.database.connection import DatabaseManager


class PostgresCaseStore:
    """Stores the complete case document while indexing ownership/status."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def get_pending(self, user_id: str, session_id: str):
        from core.cases.service import CaseRecord, CaseStatus

        async with self._db.session() as session:
            result = await session.execute(
                text(
                    """SELECT payload FROM core.case_records
                    WHERE user_id = :user_id AND session_id = :session_id
                      AND status IN (
                          :draft, :needs_information, :awaiting_confirmation, :reopened
                      )
                    ORDER BY updated_at DESC LIMIT 1"""
                ),
                {
                    "user_id": user_id,
                    "session_id": session_id,
                    "draft": CaseStatus.DRAFT.value,
                    "needs_information": CaseStatus.NEEDS_INFORMATION.value,
                    "awaiting_confirmation": CaseStatus.AWAITING_CONFIRMATION.value,
                    "reopened": CaseStatus.REOPENED.value,
                },
            )
            payload = result.scalar_one_or_none()
        return CaseRecord.model_validate(payload) if payload else None

    async def save(self, case: Any) -> None:
        payload = case.model_dump(mode="json")
        async with self._db.session() as session:
            await session.execute(
                text(
                    """INSERT INTO core.case_records
                    (case_id, user_id, session_id, status, payload, created_at, updated_at)
                    VALUES (:case_id, :user_id, :session_id, :status,
                            CAST(:payload AS jsonb), CAST(:created_at AS timestamptz),
                            CAST(:updated_at AS timestamptz))
                    ON CONFLICT (case_id) DO UPDATE SET
                      user_id = EXCLUDED.user_id,
                      session_id = EXCLUDED.session_id,
                      status = EXCLUDED.status,
                      payload = EXCLUDED.payload,
                      updated_at = EXCLUDED.updated_at"""
                ),
                {
                    "case_id": case.case_id,
                    "user_id": case.user_id,
                    "session_id": case.session_id,
                    "status": case.status.value,
                    "payload": json.dumps(payload, ensure_ascii=False),
                    "created_at": case.created_at,
                    "updated_at": case.updated_at,
                },
            )

    async def get(self, case_id: str, user_id: str):
        from core.cases.service import CaseRecord

        async with self._db.session() as session:
            result = await session.execute(
                text(
                    "SELECT payload FROM core.case_records "
                    "WHERE case_id = :case_id AND user_id = :user_id"
                ),
                {"case_id": case_id, "user_id": user_id},
            )
            payload = result.scalar_one_or_none()
        return CaseRecord.model_validate(payload) if payload else None

    async def list_for_user(self, user_id: str):
        from core.cases.service import CaseRecord

        async with self._db.session() as session:
            result = await session.execute(
                text(
                    "SELECT payload FROM core.case_records "
                    "WHERE user_id = :user_id ORDER BY updated_at DESC"
                ),
                {"user_id": user_id},
            )
            payloads = result.scalars().all()
        return [CaseRecord.model_validate(payload) for payload in payloads]

    async def list_for_operator(self, statuses: set[str]):
        from core.cases.service import CaseRecord

        if not statuses:
            return []
        placeholders = ", ".join(f":status_{index}" for index in range(len(statuses)))
        params = {f"status_{index}": status for index, status in enumerate(sorted(statuses))}
        async with self._db.session() as session:
            result = await session.execute(
                text(
                    "SELECT payload FROM core.case_records "
                    f"WHERE status IN ({placeholders}) ORDER BY updated_at DESC"
                ),
                params,
            )
            payloads = result.scalars().all()
        return [CaseRecord.model_validate(payload) for payload in payloads]

    async def find_by_dedupe(
        self,
        user_id: str,
        dedupe_key: str,
        session_id: str | None,
        statuses: set[str],
    ):
        from core.cases.service import CaseRecord

        if not statuses:
            return None
        placeholders = ", ".join(f":status_{index}" for index in range(len(statuses)))
        params: dict[str, Any] = {
            "user_id": user_id,
            "dedupe_key": dedupe_key,
        }
        params.update({f"status_{index}": status for index, status in enumerate(sorted(statuses))})
        session_clause = " AND session_id = :session_id" if session_id is not None else ""
        if session_id is not None:
            params["session_id"] = session_id
        async with self._db.session() as session:
            result = await session.execute(
                text(
                    "SELECT payload FROM core.case_records "
                    "WHERE user_id = :user_id "
                    "AND payload ->> 'dedupe_key' = :dedupe_key "
                    f"AND status IN ({placeholders}){session_clause} "
                    "ORDER BY updated_at DESC LIMIT 1"
                ),
                params,
            )
            payload = result.scalar_one_or_none()
        return CaseRecord.model_validate(payload) if payload else None


__all__ = ["PostgresCaseStore"]
