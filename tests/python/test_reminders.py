import asyncio
from datetime import UTC, datetime, timedelta

from core.events.bus import AsyncEventBus, EventType
from core.tasks.reminders import ReminderService, ReminderStatus


def test_reminder_is_user_scoped_and_emits_due_once() -> None:
    async def run() -> None:
        bus = AsyncEventBus()
        events = []
        bus.subscribe(EventType.REMINDER_DUE, events.append)
        service = ReminderService(bus)
        reminder = await service.create(
            user_id="u1",
            message="Réunion",
            due_at=datetime.now(UTC) + timedelta(seconds=10),
        )

        assert await service.get_for_user(reminder.reminder_id, "u2") is None
        due = await service.tick(now=reminder.due_at + timedelta(seconds=1))
        assert [r.status for r in due] == [ReminderStatus.DUE]
        await service.tick(now=reminder.due_at + timedelta(seconds=2))
        assert len(events) == 1

        other = await service.create(
            user_id="u2",
            message="Privé",
            due_at=datetime.now(UTC) + timedelta(seconds=10),
        )
        own_due = await service.tick(
            now=other.due_at + timedelta(seconds=1), user_id="u1"
        )
        assert own_due == []

    asyncio.run(run())


def test_reminder_rejects_naive_date() -> None:
    async def run() -> None:
        service = ReminderService()
        try:
            await service.create(user_id="u1", message="x", due_at=datetime.now())
        except ValueError as exc:
            assert "fuseau" in str(exc)
        else:
            raise AssertionError("Une date naïve doit être rejetée")

    asyncio.run(run())
