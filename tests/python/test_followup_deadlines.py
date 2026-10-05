from datetime import UTC, datetime, timedelta

import pytest

from core.events.bus import AsyncEventBus, EventType
from core.tasks.followups import FollowUpService, FollowUpStatus


@pytest.mark.asyncio
async def test_case_followup_deadline_wakes_handler_and_triggers():
    bus = AsyncEventBus()
    calls = []

    async def handler(item):
        calls.append(item.follow_up_id)

    service = FollowUpService(bus, due_handler=handler)
    item = await service.create(
        user_id="u1",
        case_id="case-1",
        session_id="sess-1",
        description="Réévaluer le manque de capacité",
        due_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    triggered = await service.tick_due()
    assert [entry.follow_up_id for entry in triggered] == [item.follow_up_id]
    assert calls == [item.follow_up_id]
    assert (await service.list_for_user("u1"))[0].status == FollowUpStatus.TRIGGERED
    await service.close()


@pytest.mark.asyncio
async def test_followup_without_case_mission_or_task_is_rejected():
    service = FollowUpService(AsyncEventBus())
    with pytest.raises(ValueError):
        await service.create(user_id="u1", description="invalid")
    await service.close()
