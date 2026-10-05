from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.notifications.service import NotificationService, NotificationStatus


async def test_notification_service_derives_user_notification_from_follow_up(tmp_path):
    bus = AsyncEventBus()
    service = NotificationService(event_bus=bus, path=tmp_path / "notifications.json")
    await bus.publish(create_event_envelope(EventType.FOLLOW_UP_TRIGGERED, "follow-up", "mission-1", {"user_id": "user-1", "mission_id": "mission-1"}))
    items = await service.list_for_user("user-1")
    assert len(items) == 1 and items[0].status == NotificationStatus.UNREAD
    assert await service.mark_read(items[0].notification_id, "other-user") is None
    assert (await service.mark_read(items[0].notification_id, "user-1")).status == NotificationStatus.READ
    service.close()


async def test_notification_service_isolates_and_archives(tmp_path):
    bus = AsyncEventBus()
    service = NotificationService(event_bus=bus, path=tmp_path / "notifications.json")
    await bus.publish(create_event_envelope(EventType.REMINDER_DUE, "reminder", "rem-1", {"user_id": "user-1"}))
    item = (await service.list_for_user("user-1"))[0]
    assert await service.delete(item.notification_id, "other-user") is False
    assert await service.delete(item.notification_id, "user-1") is True
    assert await service.list_for_user("user-1") == []
    service.close()
