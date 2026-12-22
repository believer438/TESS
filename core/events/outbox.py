"""Adaptateur outbox SQL pour rendre les événements récupérables après redémarrage."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from core.database.connection import DatabaseManager, db_manager
from core.database.models.runtime import OutboxEvent
from core.events.bus import EventEnvelope


def _tenant_id(payload: dict[str, Any]) -> UUID | None:
    value = payload.get("tenant_id")
    if not value:
        return None
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


class PostgresOutboxStore:
    """Persiste les enveloppes avant livraison aux subscribers du bus."""

    def __init__(self, manager: DatabaseManager | None = None) -> None:
        self._db = manager or db_manager

    async def append(self, event: EventEnvelope) -> None:
        async with self._db.session() as session:
            statement = (
                insert(OutboxEvent)
                .values(
                    tenant_id=_tenant_id(event.payload),
                    event_type=event.event_type,
                    aggregate_type=event.producer,
                    aggregate_id=event.event_id,
                    payload=event.model_dump(mode="json"),
                    status="PENDING",
                )
                .on_conflict_do_nothing(constraint="uq_core_outbox_event_id")
            )
            await session.execute(statement)

    async def pending(self, limit: int = 100) -> list[OutboxEvent]:
        async with self._db.session() as session:
            result = await session.execute(
                select(OutboxEvent)
                .where(OutboxEvent.status.in_(["PENDING", "FAILED"]))
                .where(
                    (OutboxEvent.next_attempt_at.is_(None))
                    | (OutboxEvent.next_attempt_at <= datetime.now(timezone.utc))
                )
                .order_by(OutboxEvent.created_at)
                .limit(max(1, min(limit, 1000)))
            )
            return list(result.scalars().all())

    async def mark_failed(
        self,
        outbox_id,
        error: str,
        *,
        retry_at=None,
        dead_letter: bool = False,
    ) -> None:
        async with self._db.session() as session:
            record = await session.get(OutboxEvent, outbox_id)
            if record is None:
                return
            record.attempts += 1
            record.status = "DEAD_LETTER" if dead_letter else "FAILED"
            record.next_attempt_at = retry_at
            record.last_error = error[:500]

    async def mark_published(self, outbox_id, *, error: str | None = None) -> None:
        async with self._db.session() as session:
            record = await session.get(OutboxEvent, outbox_id)
            if record is None:
                return
            record.attempts += 1
            if error:
                record.status = "FAILED"
                record.last_error = error[:500]
            else:
                from datetime import datetime, timezone

                record.status = "PUBLISHED"
                record.published_at = datetime.now(timezone.utc)
