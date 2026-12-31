from contextlib import asynccontextmanager
from datetime import UTC, datetime

from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.notifications.service import Notification, NotificationService, NotificationStatus
from core.persistence.durable_services import PostgresNotificationStore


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


async def test_case_lifecycle_creates_private_content_free_user_notifications(tmp_path):
    bus = AsyncEventBus()
    service = NotificationService(event_bus=bus, path=tmp_path / "notifications.json")

    await bus.publish(create_event_envelope(
        EventType.CASE_CREATED,
        "tess-case-service",
        "request-1",
        {
            "user_id": "user-1",
            "case_id": "case-1",
            "status": "NEEDS_INFORMATION",
            "description": "Texte privé qui ne doit pas apparaître ici",
        },
    ))
    await bus.publish(create_event_envelope(
        EventType.CASE_STATUS_CHANGED,
        "tess-case-service",
        "request-1",
        {
            "user_id": "user-1",
            "case_id": "case-1",
            "status": "ASSIGNED",
            "message": "Autre détail privé",
        },
    ))
    await bus.publish(create_event_envelope(
        EventType.CASE_CREATED,
        "tess-case-service",
        "request-2",
        {"user_id": "user-1", "status": "OPEN"},
    ))

    items = await service.list_for_user("user-1")
    assert len(items) == 2
    assert {item.title for item in items} == {"Dossier enregistré", "Dossier mis à jour"}
    assert all("case-1" in item.body for item in items)
    assert any("NEEDS_INFORMATION" in item.body for item in items)
    assert any("ASSIGNED" in item.body for item in items)
    assert "Texte privé" not in str(items)
    assert "Autre détail privé" not in str(items)
    service.close()


async def test_notification_replayed_event_is_created_only_once(tmp_path):
    bus = AsyncEventBus()
    service = NotificationService(event_bus=bus, path=tmp_path / "notifications.json")
    source_event = create_event_envelope(
        EventType.TASK_FAILED,
        "task-worker",
        "corr-task-failed",
        {"user_id": "user-1", "message": "Échec temporaire"},
    )
    created_events = []
    unsubscribe = bus.subscribe(
        EventType.NOTIFICATION_CREATED,
        lambda event: created_events.append(event),
    )

    await service.handle_event(source_event)
    first = (await service.list_for_user("user-1"))[0]
    await service.mark_read(first.notification_id, "user-1")
    service.close()

    restored = NotificationService(event_bus=bus, path=tmp_path / "notifications.json")
    await restored.handle_event(source_event)
    second = (await restored.list_for_user("user-1"))[0]

    assert first.notification_id == second.notification_id
    assert second.status == NotificationStatus.READ
    assert len(await restored.list_for_user("user-1")) == 1
    assert len(created_events) == 1
    unsubscribe()
    restored.close()


async def test_postgres_notification_replay_preserves_existing_read_record():
    class Result:
        def __init__(self, row):
            self.row = row

        def first(self):
            return type("Row", (), {"_mapping": self.row})() if self.row else None

    class Session:
        def __init__(self):
            self.row = None

        async def execute(self, statement, values):
            query = str(statement)
            if query.lstrip().startswith("INSERT"):
                if self.row is not None:
                    return Result(None)
                self.row = {
                    "notification_id": values["id"],
                    "user_id": values["user_id"],
                    "title": values["title"],
                    "body": values["body"],
                    "kind": values["kind"],
                    "source_event_id": values["source_event_id"],
                    "status": values["status"],
                    "read_at": values["read_at"],
                    "metadata": {"event_type": "TASK_FAILED"},
                    "created_at": values["created_at"],
                }
                return Result(self.row)
            return Result(self.row)

    class Database:
        def __init__(self):
            self.session_value = Session()

        @asynccontextmanager
        async def session(self):
            yield self.session_value

    database = Database()
    store = PostgresNotificationStore(database)
    first = Notification(
        user_id="user-1",
        title="Échec de tâche",
        body="Le traitement a échoué.",
        kind="task",
        source_event_id="evt-task-1",
    )
    created, inserted = await store.create_if_absent(first)
    database.session_value.row["status"] = NotificationStatus.READ.value
    database.session_value.row["read_at"] = datetime.now(UTC)

    replay = first.model_copy(update={"notification_id": "not_new_id"})
    existing, inserted_again = await store.create_if_absent(replay)

    assert inserted is True
    assert inserted_again is False
    assert existing.notification_id == created.notification_id
    assert existing.status == NotificationStatus.READ
