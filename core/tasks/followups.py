"""Suivis événementiels TESS — attendre un résultat sans polling aveugle."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Awaitable, Callable
from uuid import uuid4

from pydantic import BaseModel, Field

from core.events.bus import AsyncEventBus, EventEnvelope, EventType, create_event_envelope


class FollowUpStatus(StrEnum):
    WAITING = "WAITING"
    TRIGGERED = "TRIGGERED"
    CANCELLED = "CANCELLED"


class FollowUp(BaseModel):
    follow_up_id: str = Field(default_factory=lambda: f"fup_{uuid4().hex[:12]}")
    user_id: str
    description: str = Field(min_length=1, max_length=2000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    mission_id: str | None = None
    task_id: str | None = None
    case_id: str | None = None
    session_id: str | None = None
    due_at: datetime | None = None
    watch_events: list[str] = Field(default_factory=lambda: [EventType.TASK_COMPLETED, EventType.TASK_FAILED, EventType.MISSION_COMPLETED, EventType.MISSION_FAILED])
    status: FollowUpStatus = FollowUpStatus.WAITING
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    triggered_at: datetime | None = None
    last_event_id: str | None = None
    last_event_type: str | None = None
    result: dict[str, Any] = Field(default_factory=dict)


class FollowUpService:
    """Corrèle les événements du bus avec des suivis isolés par utilisateur."""

    def __init__(self, event_bus: AsyncEventBus, path: str | Path = "data/runtime/followups.json", store: Any | None = None, due_handler: Callable[[FollowUp], Awaitable[Any]] | None = None) -> None:
        self.event_bus = event_bus
        self.store = store
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._items: dict[str, FollowUp] = {}
        self._lock = asyncio.Lock()
        self._due_handler = due_handler
        self._watcher_task: asyncio.Task[None] | None = None
        if self.store is None:
            self._load()
        self._unsubscribe = [
            event_bus.subscribe(event_type, self.handle_event)
            for event_type in (
                EventType.TASK_COMPLETED,
                EventType.TASK_FAILED,
                EventType.MISSION_COMPLETED,
                EventType.MISSION_FAILED,
            )
        ]

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, list):
            return
        for item in raw:
            try:
                follow_up = FollowUp.model_validate(item)
            except ValueError:
                continue
            self._items[follow_up.follow_up_id] = follow_up

    async def _persist(self) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps([item.model_dump(mode="json") for item in self._items.values()], ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(temporary, self.path)

    async def create(
        self,
        *,
        user_id: str,
        description: str,
        mission_id: str | None = None,
        task_id: str | None = None,
        case_id: str | None = None,
        session_id: str | None = None,
        due_at: datetime | None = None,
        watch_events: list[str] | None = None,
        idempotency_key: str | None = None,
    ) -> FollowUp:
        if not mission_id and not task_id and not case_id:
            raise ValueError("mission_id, task_id ou case_id requis")
        follow_up = FollowUp(
            user_id=user_id,
            description=description,
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            mission_id=mission_id,
            task_id=task_id,
            case_id=case_id,
            session_id=session_id,
            due_at=due_at,
            watch_events=watch_events or FollowUp.model_fields["watch_events"].default_factory(),
        )
        created = True
        async with self._lock:
            if follow_up.idempotency_key:
                if self.store is None:
                    existing = next(
                        (
                            item for item in self._items.values()
                            if item.user_id == user_id
                            and item.idempotency_key == follow_up.idempotency_key
                        ),
                        None,
                    )
                    if existing is not None:
                        self._assert_same_request(existing, follow_up)
                        follow_up, created = existing, False
                else:
                    create_idempotent = getattr(self.store, "create_idempotent", None)
                    if callable(create_idempotent):
                        requested = follow_up
                        follow_up, created = await create_idempotent(requested)
                        if not created:
                            self._assert_same_request(follow_up, requested)
                    else:
                        existing = next(
                            (
                                item for item in await self.store.list_for_user(user_id)
                                if item.idempotency_key == follow_up.idempotency_key
                            ),
                            None,
                        )
                        if existing is not None:
                            self._assert_same_request(existing, follow_up)
                            follow_up, created = existing, False
                        else:
                            await self.store.save(follow_up)
            elif self.store is not None:
                await self.store.save(follow_up)
            if created and self.store is None:
                self._items[follow_up.follow_up_id] = follow_up
                await self._persist()
        if created:
            await self.event_bus.publish(
                create_event_envelope(
                    EventType.FOLLOW_UP_CREATED,
                    "tess-follow-up-service",
                    mission_id or task_id or case_id or follow_up.follow_up_id,
                    follow_up.model_dump(mode="json"),
                )
            )
        return follow_up

    @staticmethod
    def _assert_same_request(existing: FollowUp, requested: FollowUp) -> None:
        fields = (
            "description", "mission_id", "task_id", "case_id", "session_id",
            "due_at", "watch_events",
        )
        if any(getattr(existing, name) != getattr(requested, name) for name in fields):
            raise ValueError("Clé d'idempotence déjà utilisée pour un autre suivi")

    def set_due_handler(self, handler: Callable[[FollowUp], Awaitable[Any]] | None) -> None:
        self._due_handler = handler

    def start_watcher(self, interval_seconds: float = 30.0) -> None:
        if self._watcher_task is None or self._watcher_task.done():
            self._watcher_task = asyncio.create_task(self._watch_loop(interval_seconds))

    async def _watch_loop(self, interval_seconds: float) -> None:
        try:
            while True:
                await asyncio.sleep(interval_seconds)
                await self.tick_due()
        except asyncio.CancelledError:
            return

    async def tick_due(self, now: datetime | None = None) -> list[FollowUp]:
        """Déclenche les suivis échus; le Core décide ensuite de la suite."""
        moment = now or datetime.now(UTC)
        triggered: list[FollowUp] = []
        async with self._lock:
            items = await self.store.list_for_user_all() if self.store is not None else list(self._items.values())
            for item in items:
                if item.status != FollowUpStatus.WAITING or item.due_at is None or item.due_at > moment:
                    continue
                item.status = FollowUpStatus.TRIGGERED
                item.triggered_at = moment
                item.updated_at = moment
                item.last_event_type = "FOLLOW_UP_DUE"
                item.result = {**item.result, "reason": "deadline_due", "case_id": item.case_id}
                triggered.append(item.model_copy(deep=True))
                if self.store is not None:
                    await self.store.save(item)
            if triggered and self.store is None:
                await self._persist()
        for item in triggered:
            await self.event_bus.publish(create_event_envelope(EventType.FOLLOW_UP_TRIGGERED, "tess-follow-up-watcher", item.case_id or item.mission_id or item.follow_up_id, item.model_dump(mode="json")))
            if self._due_handler is not None:
                try:
                    await self._due_handler(item)
                except Exception:
                    # A wake-up failure is observable in logs/events; the
                    # follow-up remains TRIGGERED and is never faked as done.
                    import logging
                    logging.getLogger(__name__).exception("Réveil du Core échoué pour %s", item.follow_up_id)
        return triggered

    async def list_for_user(self, user_id: str) -> list[FollowUp]:
        async with self._lock:
            if self.store is not None:
                return await self.store.list_for_user(user_id)
            return [item for item in self._items.values() if item.user_id == user_id]

    async def cancel(self, follow_up_id: str, user_id: str) -> FollowUp | None:
        async with self._lock:
            item = await self.store.get_for_user(follow_up_id, user_id) if self.store is not None else self._items.get(follow_up_id)
            if item is None or item.user_id != user_id:
                return None
            if item.status == FollowUpStatus.WAITING:
                item.status = FollowUpStatus.CANCELLED
                item.updated_at = datetime.now(UTC)
                if self.store is None:
                    self._items[item.follow_up_id] = item
                    await self._persist()
                else:
                    await self.store.save(item)
            return item

    async def handle_event(self, event: EventEnvelope) -> None:
        payload = event.payload or {}
        event_mission_id = str(payload.get("mission_id") or payload.get("id") or "")
        event_task_id = str(payload.get("task_id") or "")
        triggered: list[FollowUp] = []
        async with self._lock:
            items = await self.store.list_for_user_all() if self.store is not None else list(self._items.values())
            for item in items:
                if item.status != FollowUpStatus.WAITING or event.event_type not in item.watch_events:
                    continue
                matches_mission = item.mission_id and item.mission_id == event_mission_id
                matches_task = item.task_id and item.task_id == event_task_id
                if not (matches_mission or matches_task):
                    continue
                item.status = FollowUpStatus.TRIGGERED
                item.triggered_at = datetime.now(UTC)
                item.updated_at = item.triggered_at
                item.last_event_id = event.event_id
                item.last_event_type = event.event_type
                item.result = dict(payload)
                triggered.append(item.model_copy(deep=True))
                if self.store is not None:
                    await self.store.save(item)
            if triggered:
                if self.store is None:
                    await self._persist()
        for item in triggered:
            await self.event_bus.publish(create_event_envelope(EventType.FOLLOW_UP_TRIGGERED, "tess-follow-up-service", event.correlation_id, item.model_dump(mode="json"), causation_id=event.event_id))

    async def close(self) -> None:
        if self._watcher_task is not None:
            self._watcher_task.cancel()
            await asyncio.gather(self._watcher_task, return_exceptions=True)
        for unsubscribe in self._unsubscribe:
            unsubscribe()


__all__ = ["FollowUp", "FollowUpService", "FollowUpStatus"]
