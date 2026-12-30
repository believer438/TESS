"""PostgreSQL persistence for conversation cases."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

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

    async def save(self, case: Any) -> Any:
        payload = case.model_dump(mode="json")
        try:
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
        except IntegrityError as exc:
            original = getattr(exc, "orig", None)
            diagnostic = getattr(original, "diag", None)
            constraint_name = (
                getattr(original, "constraint_name", None)
                or getattr(diagnostic, "constraint_name", None)
            )
            if constraint_name != "case_records_dedupe_unique_idx" or not case.dedupe_key:
                raise
            # The transaction has rolled back before this lookup. A concurrent
            # creator won the unique-key race; return its durable record so a
            # retry cannot invent a second case identity.
            existing = await self.find_by_dedupe(
                case.user_id,
                case.dedupe_key,
                None,
                {
                    "DRAFT", "NEEDS_INFORMATION", "AWAITING_CONFIRMATION",
                    "ASSIGNED", "ESCALATED", "REOPENED", "RUNNING",
                    "UNAVAILABLE", "FAILED",
                },
            )
            if existing is None:
                raise
            return existing
        return case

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

    async def consume_pending_action(
        self,
        *,
        case_id: str,
        user_id: str,
        session_id: str,
        operation_hash: str,
    ) -> bool:
        """Claim a matching confirmation with one conditional PostgreSQL UPDATE."""
        async with self._db.session() as session:
            result = await session.execute(
                text(
                    """UPDATE core.case_records
                    SET payload = jsonb_set(
                          payload,
                          '{collected,pending_action,consumed_at}',
                          to_jsonb(CAST(:consumed_at AS text)),
                          true
                        ),
                        updated_at = CAST(:consumed_at AS timestamptz)
                    WHERE case_id = :case_id
                      AND user_id = :user_id
                      AND session_id = :session_id
                      AND status = 'AWAITING_CONFIRMATION'
                      AND payload #>> '{collected,pending_action,operation_hash}' = :operation_hash
                      AND payload #>> '{collected,pending_action,user_id}' = :user_id
                      AND payload #>> '{collected,pending_action,session_id}' = :session_id
                      AND payload #>> '{collected,pending_action,consumed_at}' IS NULL
                      AND CAST(payload #>> '{collected,pending_action,expires_at}' AS timestamptz)
                          > CAST(:consumed_at AS timestamptz)
                    RETURNING case_id"""
                ),
                {
                    "case_id": case_id,
                    "user_id": user_id,
                    "session_id": session_id,
                    "operation_hash": operation_hash,
                    "consumed_at": datetime.now(UTC).isoformat(),
                },
            )
            return result.scalar_one_or_none() is not None

    async def get_for_operator(self, case_id: str):
        """Load a case for an API caller already authorized as an operator."""
        from core.cases.service import CaseRecord

        async with self._db.session() as session:
            result = await session.execute(
                text("SELECT payload FROM core.case_records WHERE case_id = :case_id"),
                {"case_id": case_id},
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
