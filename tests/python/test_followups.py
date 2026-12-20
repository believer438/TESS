import pytest

from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.tasks.followups import FollowUpService, FollowUpStatus


async def test_follow_up_triggers_only_on_matching_task_event(tmp_path):
    bus = AsyncEventBus()
    service = FollowUpService(bus, path=tmp_path / "followups.json")
    triggered = []
    bus.subscribe(EventType.FOLLOW_UP_TRIGGERED, triggered.append)
    item = await service.create(user_id="user-1", description="Surveiller la tâche", task_id="task-1")

    await bus.publish(create_event_envelope(EventType.TASK_COMPLETED, "worker", "corr-1", {"task_id": "other"}))
    assert (await service.list_for_user("user-1"))[0].status == FollowUpStatus.WAITING
    await bus.publish(create_event_envelope(EventType.TASK_COMPLETED, "worker", "corr-1", {"task_id": "task-1", "result": "ok"}))

    stored = (await service.list_for_user("user-1"))[0]
    assert stored.follow_up_id == item.follow_up_id
    assert stored.status == FollowUpStatus.TRIGGERED
    assert stored.last_event_type == EventType.TASK_COMPLETED
    assert triggered and triggered[0].payload["follow_up_id"] == item.follow_up_id
    await service.close()


async def test_follow_up_isolation_and_cancel(tmp_path):
    service = FollowUpService(AsyncEventBus(), path=tmp_path / "followups.json")
    item = await service.create(user_id="user-1", description="Attendre la mission", mission_id="mission-1")
    assert await service.cancel(item.follow_up_id, "other-user") is None
    cancelled = await service.cancel(item.follow_up_id, "user-1")
    assert cancelled is not None and cancelled.status == FollowUpStatus.CANCELLED
    await service.close()


async def test_follow_up_survives_restart(tmp_path):
    path = tmp_path / "followups.json"
    bus = AsyncEventBus()
    first = FollowUpService(bus, path=path)
    item = await first.create(
        user_id="user-1",
        description="Suivre après redémarrage",
        task_id="task-1",
        idempotency_key="request-1",
    )
    await first.close()

    second = FollowUpService(bus, path=path)
    restored = (await second.list_for_user("user-1"))[0]
    assert restored.follow_up_id == item.follow_up_id
    replay = await second.create(
        user_id="user-1",
        description="Suivre après redémarrage",
        task_id="task-1",
        idempotency_key="request-1",
    )
    assert replay.follow_up_id == item.follow_up_id
    with pytest.raises(ValueError, match="autre suivi"):
        await second.create(
            user_id="user-1",
            description="Autre demande",
            task_id="task-2",
            idempotency_key="request-1",
        )
    await bus.publish(create_event_envelope(EventType.TASK_COMPLETED, "worker", "corr-restart", {"task_id": "task-1"}))
    assert (await second.list_for_user("user-1"))[0].status == FollowUpStatus.TRIGGERED
    await second.close()


async def test_follow_up_idempotency_is_scoped_to_the_user(tmp_path):
    bus = AsyncEventBus()
    service = FollowUpService(bus, path=tmp_path / "followups.json")
    published = []
    bus.subscribe(EventType.FOLLOW_UP_CREATED, published.append)
    first = await service.create(
        user_id="user-1", description="Suivre", case_id="case-1", idempotency_key="same-key"
    )
    replay = await service.create(
        user_id="user-1", description="Suivre", case_id="case-1", idempotency_key="same-key"
    )
    other_user = await service.create(
        user_id="user-2", description="Suivre", case_id="case-1", idempotency_key="same-key"
    )
    assert replay.follow_up_id == first.follow_up_id
    assert other_user.follow_up_id != first.follow_up_id
    assert len(published) == 2
    await service.close()
