"""Worker de reprise outbox : retry borné, backoff et dead-letter."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Protocol
from uuid import uuid4

from core.events.bus import EventEnvelope


@dataclass
class InMemoryOutboxItem:
    event: EventEnvelope
    outbox_id: str = field(default_factory=lambda: f"out_{uuid4().hex[:12]}")
    status: str = "PENDING"
    attempts: int = 0
    next_attempt_at: datetime | None = None
    last_error: str | None = None


class OutboxStore(Protocol):
    async def pending(self, limit: int = 100): ...
    async def mark_published(self, outbox_id, *, error: str | None = None) -> None: ...
    async def mark_failed(self, outbox_id, error: str, *, retry_at: datetime | None = None, dead_letter: bool = False) -> None: ...


class InMemoryOutboxStore:
    """Store déterministe pour Phase 0 et tests de reprise."""

    def __init__(self) -> None:
        self.items: dict[str, InMemoryOutboxItem] = {}

    async def append(self, event: EventEnvelope) -> None:
        if any(item.event.event_id == event.event_id for item in self.items.values()):
            return
        item = InMemoryOutboxItem(event=event)
        self.items[item.outbox_id] = item

    async def pending(self, limit: int = 100) -> list[InMemoryOutboxItem]:
        now = datetime.now(timezone.utc)
        candidates = [item for item in self.items.values() if item.status in {"PENDING", "FAILED"} and (item.next_attempt_at is None or item.next_attempt_at <= now)]
        return candidates[: max(1, min(limit, 1000))]

    async def mark_published(self, outbox_id, *, error: str | None = None) -> None:
        item = self.items.get(str(outbox_id))
        if item:
            item.status = "PUBLISHED" if error is None else "FAILED"
            item.last_error = error

    async def mark_failed(self, outbox_id, error: str, *, retry_at: datetime | None = None, dead_letter: bool = False) -> None:
        item = self.items.get(str(outbox_id))
        if item:
            item.attempts += 1
            item.status = "DEAD_LETTER" if dead_letter else "FAILED"
            item.next_attempt_at = retry_at
            item.last_error = error[:500]


def envelope_from_outbox_record(record) -> EventEnvelope:
    if isinstance(record, InMemoryOutboxItem):
        return record.event
    return EventEnvelope.model_validate(dict(record.payload or {}))


class OutboxWorker:
    def __init__(self, store: OutboxStore, dispatcher: Callable[[EventEnvelope], Awaitable[None]], *, max_attempts: int = 5, base_backoff_seconds: float = 1.0) -> None:
        self.store = store
        self.dispatcher = dispatcher
        self.max_attempts = max(1, max_attempts)
        self.base_backoff_seconds = max(0.0, base_backoff_seconds)

    async def run_once(self, limit: int = 100) -> dict[str, int]:
        counters = {"processed": 0, "succeeded": 0, "retried": 0, "dead_lettered": 0}
        for record in await self.store.pending(limit):
            counters["processed"] += 1
            outbox_id = getattr(record, "outbox_id", getattr(record, "id", ""))
            try:
                await self.dispatcher(envelope_from_outbox_record(record))
            except Exception as exc:  # noqa: BLE001 - frontière externe
                attempts = int(getattr(record, "attempts", 0)) + 1
                dead = attempts >= self.max_attempts
                retry_at = None if dead else datetime.now(timezone.utc) + timedelta(seconds=self.base_backoff_seconds * (2 ** (attempts - 1)))
                await self.store.mark_failed(outbox_id, str(exc), retry_at=retry_at, dead_letter=dead)
                counters["dead_lettered" if dead else "retried"] += 1
            else:
                await self.store.mark_published(outbox_id)
                counters["succeeded"] += 1
        return counters

    async def run_forever(self, stop: asyncio.Event, *, poll_seconds: float = 1.0) -> None:
        while not stop.is_set():
            await self.run_once()
            try:
                await asyncio.wait_for(stop.wait(), timeout=max(0.05, poll_seconds))
            except asyncio.TimeoutError:
                continue
