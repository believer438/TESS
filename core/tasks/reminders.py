"""Rappels TESS — échéances contrôlées et provider-neutral."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field

from core.events.bus import AsyncEventBus, EventType, create_event_envelope


class ReminderStatus(StrEnum):
    PENDING = "PENDING"
    DUE = "DUE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class Reminder(BaseModel):
    reminder_id: str = Field(default_factory=lambda: f"rem_{uuid4().hex[:12]}")
    user_id: str
    message: str = Field(min_length=1, max_length=2000)
    due_at: datetime
    channel: str = "in_app"
    mission_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    status: ReminderStatus = ReminderStatus.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    emitted_at: datetime | None = None


class ReminderStore(Protocol):
    async def save(self, reminder: Reminder) -> None: ...

    async def list_for_user(self, user_id: str) -> list[Reminder]: ...

    async def get_for_user(self, reminder_id: str, user_id: str) -> Reminder | None: ...

    async def list_due(
        self, now: datetime, user_id: str | None = None
    ) -> list[Reminder]: ...


class ReminderService:
    """Store et scheduler minimal, testable et isolé par ``user_id``."""

    def __init__(
        self,
        event_bus: AsyncEventBus | None = None,
        store: ReminderStore | None = None,
    ) -> None:
        self.event_bus = event_bus
        self.store = store
        self._reminders: dict[str, Reminder] = {}
        self._lock = asyncio.Lock()

    async def create(
        self,
        *,
        user_id: str,
        message: str,
        due_at: datetime,
        channel: str = "in_app",
        mission_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Reminder:
        if due_at.tzinfo is None:
            raise ValueError("due_at doit contenir un fuseau horaire")
        if due_at <= datetime.now(UTC):
            raise ValueError("due_at doit être dans le futur")
        reminder = Reminder(
            user_id=user_id,
            message=message,
            due_at=due_at.astimezone(UTC),
            channel=channel,
            mission_id=mission_id,
            metadata=dict(metadata or {}),
        )
        async with self._lock:
            self._reminders[reminder.reminder_id] = reminder
        if self.store is not None:
            await self.store.save(reminder)
        if self.event_bus is not None:
            await self.event_bus.publish(
                create_event_envelope(
                    EventType.REMINDER_CREATED,
                    "tess-reminder-service",
                    mission_id or reminder.reminder_id,
                    reminder.model_dump(mode="json"),
                )
            )
        return reminder

    async def list_for_user(self, user_id: str) -> list[Reminder]:
        if self.store is not None:
            return await self.store.list_for_user(user_id)
        async with self._lock:
            return [r for r in self._reminders.values() if r.user_id == user_id]

    async def get_for_user(self, reminder_id: str, user_id: str) -> Reminder | None:
        if self.store is not None:
            return await self.store.get_for_user(reminder_id, user_id)
        async with self._lock:
            reminder = self._reminders.get(reminder_id)
            return reminder if reminder is not None and reminder.user_id == user_id else None

    async def complete(self, reminder_id: str, user_id: str) -> Reminder | None:
        if self.store is not None:
            reminder = await self.store.get_for_user(reminder_id, user_id)
            if reminder is None:
                return None
            if reminder.status not in {ReminderStatus.COMPLETED, ReminderStatus.CANCELLED}:
                reminder.status = ReminderStatus.COMPLETED
                reminder.updated_at = datetime.now(UTC)
            await self.store.save(reminder)
            return reminder
        async with self._lock:
            reminder = self._reminders.get(reminder_id)
            if reminder is None or reminder.user_id != user_id:
                return None
            if reminder.status not in {ReminderStatus.COMPLETED, ReminderStatus.CANCELLED}:
                reminder.status = ReminderStatus.COMPLETED
                reminder.updated_at = datetime.now(UTC)
            if self.store is not None:
                await self.store.save(reminder)
            return reminder

    async def cancel(self, reminder_id: str, user_id: str) -> Reminder | None:
        if self.store is not None:
            reminder = await self.store.get_for_user(reminder_id, user_id)
            if reminder is None:
                return None
            if reminder.status != ReminderStatus.COMPLETED:
                reminder.status = ReminderStatus.CANCELLED
                reminder.updated_at = datetime.now(UTC)
            await self.store.save(reminder)
            return reminder
        async with self._lock:
            reminder = self._reminders.get(reminder_id)
            if reminder is None or reminder.user_id != user_id:
                return None
            if reminder.status != ReminderStatus.COMPLETED:
                reminder.status = ReminderStatus.CANCELLED
                reminder.updated_at = datetime.now(UTC)
            if self.store is not None:
                await self.store.save(reminder)
            return reminder

    async def tick(
        self, *, now: datetime | None = None, user_id: str | None = None
    ) -> list[Reminder]:
        """Passe les rappels échus à DUE et publie chaque événement une seule fois."""
        current = (now or datetime.now(UTC)).astimezone(UTC)
        if self.store is not None:
            due = await self.store.list_due(current, user_id)
            for reminder in due:
                reminder.status = ReminderStatus.DUE
                reminder.emitted_at = current
                reminder.updated_at = current
                await self.store.save(reminder)
            await self._publish_due(due)
            return due
        async with self._lock:
            due = [
                r
                for r in self._reminders.values()
                if r.status == ReminderStatus.PENDING and r.due_at <= current
                and (user_id is None or r.user_id == user_id)
            ]
            for reminder in due:
                reminder.status = ReminderStatus.DUE
                reminder.emitted_at = current
                reminder.updated_at = current

        for reminder in due:
            if self.store is not None:
                await self.store.save(reminder)
        await self._publish_due(due)
        return due

    async def _publish_due(self, due: list[Reminder]) -> None:
        if self.event_bus is None:
            return
        for reminder in due:
            await self.event_bus.publish(
                create_event_envelope(
                    EventType.REMINDER_DUE,
                    "tess-reminder-service",
                    reminder.mission_id or reminder.reminder_id,
                    reminder.model_dump(mode="json"),
                )
            )


__all__ = ["Reminder", "ReminderService", "ReminderStatus"]
