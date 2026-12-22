"""Stores PostgreSQL optionnels pour les services applicatifs.

Les services restent utilisables sans base en Phase 0, mais bootstrap_platform
branche ces stores quand PostgreSQL est disponible. Le payload JSON est la
représentation sérialisée du contrat Pydantic ; les colonnes d'index gardent
les requêtes d'appartenance et d'échéance efficaces.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid5, NAMESPACE_URL

from sqlalchemy import text

from core.database.connection import DatabaseManager
from core.learning.service import FeedbackEntry, PromotedKnowledge
from agents.surveillance.models import AnomalyType, MonitoringAlert
from core.communication.channels import InboundChannelMessage
from core.iot.service import SensorReading
from core.tasks.reminders import Reminder
from core.tasks.followups import FollowUp
from core.notifications.service import Notification
from core.memory.service import UserMemoryItem
from core.conversations.service import ConversationMessage, ConversationSummary


class PostgresConversationStore:
    """Store PostgreSQL des conversations et messages, isolé par user UUID."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    @staticmethod
    def _conversation_id(user_id: str, session_id: str) -> UUID:
        return uuid5(NAMESPACE_URL, f"tess:conversation:{user_id}:{session_id}")

    async def append_turn(
        self, *, user_id: str, session_id: str, role: str, content: str,
        mode: str = "assistant", title: str | None = None,
    ) -> ConversationSummary:
        conversation_id = self._conversation_id(user_id, session_id)
        now = datetime.now(timezone.utc)
        async with self._database.session() as session:
            await session.execute(text("""
                INSERT INTO core.conversations
                  (id, user_id, title, channel, status, context, created_at, updated_at)
                VALUES (:id, :user_id, :title, 'chat', 'active',
                        CAST(:context AS jsonb), :created_at, :updated_at)
                ON CONFLICT (id) DO UPDATE SET
                  title = CASE
                    WHEN CAST(:title_update AS text) IS NOT NULL
                         AND NULLIF(CAST(:title_update AS text), '') IS NOT NULL
                    THEN CAST(:title_update AS text)
                    ELSE core.conversations.title
                  END,
                  updated_at = EXCLUDED.updated_at
            """), {
                "id": conversation_id, "user_id": UUID(user_id),
                "title": (title or "Nouvelle conversation")[:128],
                "title_update": title[:128] if title else None,
                "context": _json({"session_id": session_id, "mode": mode}),
                "created_at": now, "updated_at": now,
            })
            await session.execute(text("""
                INSERT INTO core.messages
                  (id, conversation_id, role, content, content_type, metadata, created_at, updated_at)
                VALUES (gen_random_uuid(), :conversation_id, :role, :content, 'text', '{}', :created_at, :updated_at)
            """), {
                "conversation_id": conversation_id, "role": role,
                "content": content, "created_at": now, "updated_at": now,
            })
        return ConversationSummary(
            id=session_id, title=(title or "Nouvelle conversation")[:128], mode=mode,
            created_at=now, updated_at=now,
        )

    async def list_for_user(self, user_id: str, search: str = "") -> list[ConversationSummary]:
        pattern = f"%{search.strip()}%" if search.strip() else "%"
        async with self._database.session() as session:
            result = await session.execute(text("""
                SELECT c.context->>'session_id' AS session_id, c.title,
                       c.context->>'mode' AS mode, c.created_at, c.updated_at
                FROM core.conversations c
                WHERE c.user_id = :user_id
                  AND (c.title ILIKE :pattern OR EXISTS (
                    SELECT 1 FROM core.messages m
                    WHERE m.conversation_id = c.id AND m.content ILIKE :pattern
                  ))
                ORDER BY c.updated_at DESC
            """), {"user_id": UUID(user_id), "pattern": pattern})
            return [ConversationSummary(
                id=row.session_id, title=row.title or "Nouvelle conversation",
                mode=row.mode or "assistant", created_at=row.created_at,
                updated_at=row.updated_at,
            ) for row in result.all() if row.session_id]

    async def messages_for_user(self, user_id: str, session_id: str) -> list[ConversationMessage] | None:
        conversation_id = self._conversation_id(user_id, session_id)
        async with self._database.session() as session:
            result = await session.execute(text("""
                SELECT m.id, m.role, m.content, m.created_at
                FROM core.messages m
                JOIN core.conversations c ON c.id = m.conversation_id
                WHERE c.id = :conversation_id AND c.user_id = :user_id
                ORDER BY m.created_at, m.id
            """), {"conversation_id": conversation_id, "user_id": UUID(user_id)})
            rows = result.all()
            if not rows:
                exists = await session.execute(text("SELECT 1 FROM core.conversations WHERE id=:id AND user_id=:user_id"), {"id": conversation_id, "user_id": UUID(user_id)})
                if exists.first() is None:
                    return None
            return [ConversationMessage(id=str(row.id), role=row.role, content=row.content, created_at=row.created_at) for row in rows]

    async def delete(self, user_id: str, session_id: str) -> bool:
        conversation_id = self._conversation_id(user_id, session_id)
        async with self._database.session() as session:
            result = await session.execute(text("DELETE FROM core.conversations WHERE id=:id AND user_id=:user_id"), {"id": conversation_id, "user_id": UUID(user_id)})
            return bool(result.rowcount)


class PostgresReminderStore:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    async def save(self, reminder: Reminder) -> None:
        payload = reminder.model_dump(mode="json")
        async with self._database.session() as session:
            await session.execute(
                text(
                    """
                    INSERT INTO core.reminders
                      (reminder_id, user_id, status, due_at, payload, created_at, updated_at)
                    VALUES (:id, :user_id, :status, :due_at, CAST(:payload AS jsonb),
                            :created_at, :updated_at)
                    ON CONFLICT (reminder_id) DO UPDATE SET
                      status = EXCLUDED.status, due_at = EXCLUDED.due_at,
                      payload = EXCLUDED.payload, updated_at = EXCLUDED.updated_at
                    """
                ),
                {
                    "id": reminder.reminder_id,
                    "user_id": reminder.user_id,
                    "status": reminder.status.value,
                    "due_at": reminder.due_at,
                    "payload": _json(payload),
                    "created_at": reminder.created_at,
                    "updated_at": reminder.updated_at,
                },
            )

    async def list_for_user(self, user_id: str) -> list[Reminder]:
        async with self._database.session() as session:
            result = await session.execute(
                text(
                    "SELECT payload FROM core.reminders "
                    "WHERE user_id = :user_id ORDER BY due_at, created_at"
                ),
                {"user_id": user_id},
            )
            return [Reminder.model_validate(row[0]) for row in result.all()]

    async def get_for_user(self, reminder_id: str, user_id: str) -> Reminder | None:
        async with self._database.session() as session:
            result = await session.execute(
                text(
                    "SELECT payload FROM core.reminders "
                    "WHERE reminder_id = :id AND user_id = :user_id"
                ),
                {"id": reminder_id, "user_id": user_id},
            )
            row = result.first()
            return Reminder.model_validate(row[0]) if row else None


class PostgresFollowUpStore:
    """Store PostgreSQL du contrat follow-up, isolé par user_id."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    async def save(self, item: FollowUp) -> None:
        async with self._database.session() as session:
            await session.execute(text("""
                INSERT INTO core.follow_ups
                  (follow_up_id, user_id, mission_id, task_id, case_id, session_id, due_at, description, idempotency_key, watch_events,
                   status, triggered_at, last_event_id, last_event_type, result, created_at, updated_at)
                VALUES (:id, :user_id, :mission_id, :task_id, :case_id, :session_id, :due_at, :description, :idempotency_key, CAST(:watch_events AS jsonb),
                        :status, :triggered_at, :last_event_id, :last_event_type,
                        CAST(:result AS jsonb), :created_at, :updated_at)
                ON CONFLICT (follow_up_id) DO UPDATE SET
                  status=EXCLUDED.status, triggered_at=EXCLUDED.triggered_at,
                  last_event_id=EXCLUDED.last_event_id, last_event_type=EXCLUDED.last_event_type,
                  result=EXCLUDED.result, idempotency_key=EXCLUDED.idempotency_key,
                  updated_at=EXCLUDED.updated_at
            """), {"id": item.follow_up_id, "user_id": item.user_id, "mission_id": item.mission_id,
                   "task_id": item.task_id, "case_id": item.case_id, "session_id": item.session_id, "due_at": item.due_at, "description": item.description,
                   "idempotency_key": item.idempotency_key,
                   "watch_events": _json(item.watch_events),
                   "status": item.status.value, "triggered_at": item.triggered_at,
                   "last_event_id": item.last_event_id, "last_event_type": item.last_event_type,
                   "result": _json(item.result), "created_at": item.created_at, "updated_at": item.updated_at})

    async def create_idempotent(self, item: FollowUp) -> tuple[FollowUp, bool]:
        """Insert once per user/key under the database unique index."""
        if not item.idempotency_key:
            await self.save(item)
            return item, True
        async with self._database.session() as session:
            inserted = await session.execute(
                text("""
                    INSERT INTO core.follow_ups
                      (follow_up_id, user_id, mission_id, task_id, case_id, session_id, due_at,
                       description, idempotency_key, watch_events, status, triggered_at,
                       last_event_id, last_event_type, result, created_at, updated_at)
                    VALUES
                      (:id, :user_id, :mission_id, :task_id, :case_id, :session_id, :due_at,
                       :description, :idempotency_key, CAST(:watch_events AS jsonb), :status,
                       :triggered_at, :last_event_id, :last_event_type, CAST(:result AS jsonb),
                       :created_at, :updated_at)
                    ON CONFLICT (user_id, idempotency_key)
                      WHERE idempotency_key IS NOT NULL DO NOTHING
                    RETURNING follow_up_id
                """),
                {
                    "id": item.follow_up_id,
                    "user_id": item.user_id,
                    "mission_id": item.mission_id,
                    "task_id": item.task_id,
                    "case_id": item.case_id,
                    "session_id": item.session_id,
                    "due_at": item.due_at,
                    "description": item.description,
                    "idempotency_key": item.idempotency_key,
                    "watch_events": _json(item.watch_events),
                    "status": item.status.value,
                    "triggered_at": item.triggered_at,
                    "last_event_id": item.last_event_id,
                    "last_event_type": item.last_event_type,
                    "result": _json(item.result),
                    "created_at": item.created_at,
                    "updated_at": item.updated_at,
                },
            )
            if inserted.scalar_one_or_none() is not None:
                return item, True
            existing = await session.execute(
                text("""
                    SELECT follow_up_id, user_id, mission_id, task_id, case_id, session_id,
                           due_at, description, idempotency_key, watch_events, status,
                           triggered_at, last_event_id, last_event_type, result, created_at,
                           updated_at
                    FROM core.follow_ups
                    WHERE user_id=:user_id AND idempotency_key=:idempotency_key
                """),
                {"user_id": item.user_id, "idempotency_key": item.idempotency_key},
            )
            row = existing.first()
            if row is None:
                raise RuntimeError("Suivi idempotent introuvable après conflit d'insertion")
            return self._row(row), False

    async def list_for_user(self, user_id: str) -> list[FollowUp]:
        async with self._database.session() as session:
            result = await session.execute(text("SELECT follow_up_id, user_id, mission_id, task_id, case_id, session_id, due_at, description, idempotency_key, watch_events, status, triggered_at, last_event_id, last_event_type, result, created_at, updated_at FROM core.follow_ups WHERE user_id=:user_id ORDER BY created_at"), {"user_id": user_id})
            return [self._row(row) for row in result.all()]

    async def list_for_user_all(self) -> list[FollowUp]:
        async with self._database.session() as session:
            result = await session.execute(text("SELECT follow_up_id, user_id, mission_id, task_id, case_id, session_id, due_at, description, idempotency_key, watch_events, status, triggered_at, last_event_id, last_event_type, result, created_at, updated_at FROM core.follow_ups ORDER BY created_at"))
            return [self._row(row) for row in result.all()]

    async def get_for_user(self, follow_up_id: str, user_id: str) -> FollowUp | None:
        async with self._database.session() as session:
            result = await session.execute(text("SELECT follow_up_id, user_id, mission_id, task_id, case_id, session_id, due_at, description, idempotency_key, watch_events, status, triggered_at, last_event_id, last_event_type, result, created_at, updated_at FROM core.follow_ups WHERE follow_up_id=:id AND user_id=:user_id"), {"id": follow_up_id, "user_id": user_id})
            row = result.first()
            return self._row(row) if row else None

    @staticmethod
    def _row(row: Any) -> FollowUp:
        values = dict(row._mapping)
        values["watch_events"] = values.get("watch_events") or []
        values["result"] = values.get("result") or {}
        return FollowUp.model_validate(values)


class PostgresNotificationStore:
    """Store PostgreSQL des notifications in-app."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    async def create_if_absent(self, item: Notification) -> tuple[Notification, bool]:
        """Persist one notification per source event without overwriting its read state."""
        values = {
            "id": item.notification_id,
            "user_id": item.user_id,
            "title": item.title,
            "body": item.body,
            "kind": item.kind,
            "source_event_id": item.source_event_id,
            "status": item.status.value,
            "read_at": item.read_at,
            "metadata": _json(item.metadata),
            "created_at": item.created_at,
        }
        async with self._database.session() as session:
            result = await session.execute(text("""
                INSERT INTO core.notifications
                  (notification_id, user_id, title, body, kind, source_event_id, status, read_at, metadata, created_at)
                VALUES (:id, :user_id, :title, :body, :kind, :source_event_id, :status, :read_at, CAST(:metadata AS jsonb), :created_at)
                ON CONFLICT (user_id, source_event_id) DO NOTHING
                RETURNING notification_id, user_id, title, body, kind, source_event_id, status, read_at, metadata, created_at
            """), values)
            row = result.first()
            if row:
                return self._row(row), True
            result = await session.execute(text("""
                SELECT notification_id, user_id, title, body, kind, source_event_id, status, read_at, metadata, created_at
                FROM core.notifications
                WHERE user_id=:user_id AND source_event_id=:source_event_id
            """), {"user_id": item.user_id, "source_event_id": item.source_event_id})
            row = result.first()
        if row is None:
            raise RuntimeError("Notification conflict sans enregistrement durable")
        return self._row(row), False

    async def save(self, item: Notification) -> None:
        async with self._database.session() as session:
            await session.execute(text("""
                INSERT INTO core.notifications
                  (notification_id, user_id, title, body, kind, source_event_id, status, read_at, metadata, created_at)
                VALUES (:id, :user_id, :title, :body, :kind, :source_event_id, :status, :read_at, CAST(:metadata AS jsonb), :created_at)
                ON CONFLICT (user_id, source_event_id) DO UPDATE SET
                  status=EXCLUDED.status, read_at=EXCLUDED.read_at, metadata=EXCLUDED.metadata
            """), {"id": item.notification_id, "user_id": item.user_id, "title": item.title, "body": item.body,
                   "kind": item.kind, "source_event_id": item.source_event_id, "status": item.status.value,
                   "read_at": item.read_at, "metadata": _json(item.metadata), "created_at": item.created_at})

    async def list_for_user(self, user_id: str, *, include_archived: bool = False) -> list[Notification]:
        async with self._database.session() as session:
            archived_clause = "" if include_archived else " AND status <> 'ARCHIVED'"
            result = await session.execute(text("SELECT notification_id, user_id, title, body, kind, source_event_id, status, read_at, metadata, created_at FROM core.notifications WHERE user_id=:user_id" + archived_clause + " ORDER BY created_at DESC"), {"user_id": user_id})
            return [self._row(row) for row in result.all()]

    async def get_for_user(self, notification_id: str, user_id: str) -> Notification | None:
        async with self._database.session() as session:
            result = await session.execute(text("SELECT notification_id, user_id, title, body, kind, source_event_id, status, read_at, metadata, created_at FROM core.notifications WHERE notification_id=:id AND user_id=:user_id"), {"id": notification_id, "user_id": user_id})
            row = result.first()
            return self._row(row) if row else None

    async def mark_all_read(self, user_id: str) -> int:
        async with self._database.session() as session:
            result = await session.execute(text("UPDATE core.notifications SET status='READ', read_at=now() WHERE user_id=:user_id AND status='UNREAD'"), {"user_id": user_id})
            return int(result.rowcount or 0)

    @staticmethod
    def _row(row: Any) -> Notification:
        values = dict(row._mapping)
        values["metadata"] = values.pop("metadata", None) or {}
        return Notification.model_validate(values)


class PostgresUserMemoryStore:
    """Store PostgreSQL des préférences explicitement autorisées."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    async def save(self, user_id: str, item: UserMemoryItem) -> None:
        async with self._database.session() as session:
            await session.execute(text("""
                INSERT INTO core.user_preferences (user_id, preference_key, value, updated_at)
                VALUES (:user_id, :key, CAST(:value AS jsonb), :updated_at)
                ON CONFLICT (user_id, preference_key) DO UPDATE SET value=EXCLUDED.value, updated_at=EXCLUDED.updated_at
            """), {"user_id": user_id, "key": item.key, "value": _json(item.value), "updated_at": item.updated_at})

    async def list_for_user(self, user_id: str) -> list[UserMemoryItem]:
        async with self._database.session() as session:
            result = await session.execute(text("SELECT preference_key, value, updated_at FROM core.user_preferences WHERE user_id=:user_id ORDER BY preference_key"), {"user_id": user_id})
            return [UserMemoryItem(key=row[0], value=row[1], updated_at=row[2]) for row in result.all()]

    async def delete(self, user_id: str, key: str) -> bool:
        async with self._database.session() as session:
            result = await session.execute(text("DELETE FROM core.user_preferences WHERE user_id=:user_id AND preference_key=:key"), {"user_id": user_id, "key": key})
            return bool(result.rowcount)

    async def list_due(
        self, now: datetime, user_id: str | None = None
    ) -> list[Reminder]:
        clause = "AND user_id = :user_id" if user_id is not None else ""
        params: dict[str, Any] = {"now": now}
        if user_id is not None:
            params["user_id"] = user_id
        async with self._database.session() as session:
            result = await session.execute(
                text(
                    "SELECT payload FROM core.reminders "
                    "WHERE status = 'PENDING' AND due_at <= :now " + clause
                ),
                params,
            )
            return [Reminder.model_validate(row[0]) for row in result.all()]


class PostgresLearningStore:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    async def save_feedback(self, entry: FeedbackEntry) -> None:
        await self._save("learning_feedback", entry.feedback_id, entry.user_id, entry.model_dump(mode="json"))

    async def get_feedback(self, feedback_id: str) -> FeedbackEntry | None:
        payload = await self._get("learning_feedback", feedback_id)
        return FeedbackEntry.model_validate(payload) if payload else None

    async def list_feedback_for_user(self, user_id: str) -> list[FeedbackEntry]:
        return [
            FeedbackEntry.model_validate(payload)
            for payload in await self._list("learning_feedback", user_id)
        ]

    async def save_knowledge(self, knowledge: PromotedKnowledge) -> None:
        await self._save("learning_knowledge", knowledge.knowledge_id, None, knowledge.model_dump(mode="json"))

    async def list_knowledge(self, domain: str | None = None) -> list[PromotedKnowledge]:
        values = [
            PromotedKnowledge.model_validate(payload)
            for payload in await self._list("learning_knowledge", None)
        ]
        return [value for value in values if domain is None or value.domain == domain]

    async def _save(
        self, table: str, record_id: str, user_id: str | None, payload: dict[str, Any]
    ) -> None:
        async with self._database.session() as session:
            await session.execute(
                text(
                    f"""
                    INSERT INTO core.{table}
                      (record_id, user_id, payload, created_at, updated_at)
                    VALUES (:id, :user_id, CAST(:payload AS jsonb), now(), now())
                    ON CONFLICT (record_id) DO UPDATE SET
                      user_id = EXCLUDED.user_id, payload = EXCLUDED.payload,
                      updated_at = now()
                    """
                ),
                {"id": record_id, "user_id": user_id, "payload": _json(payload)},
            )

    async def _get(self, table: str, record_id: str) -> dict[str, Any] | None:
        async with self._database.session() as session:
            result = await session.execute(
                text(f"SELECT payload FROM core.{table} WHERE record_id = :id"),
                {"id": record_id},
            )
            row = result.first()
            return row[0] if row else None

    async def _list(self, table: str, user_id: str | None) -> list[dict[str, Any]]:
        clause = "WHERE user_id = :user_id" if user_id is not None else ""
        async with self._database.session() as session:
            result = await session.execute(
                text(f"SELECT payload FROM core.{table} {clause} ORDER BY created_at"),
                {"user_id": user_id} if user_id is not None else {},
            )
            return [row[0] for row in result.all()]


class PostgresMonitoringStore:
    """Persiste les alertes système sans donner d'accès DB aux agents."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    async def add_alert(self, alert: MonitoringAlert) -> None:
        async with self._database.session() as session:
            await session.execute(
                text(
                    """
                    INSERT INTO core.monitoring_alerts
                      (alert_id, severity, anomaly_type, source, message,
                       timestamp, correlation_id, metadata)
                    VALUES (:id, :severity, :anomaly_type, :source, :message,
                            :timestamp, :correlation_id, CAST(:metadata AS jsonb))
                    ON CONFLICT (alert_id) DO NOTHING
                    """
                ),
                {
                    "id": alert.alert_id,
                    "severity": alert.severity,
                    "anomaly_type": alert.anomaly_type.value,
                    "source": alert.source,
                    "message": alert.message,
                    "timestamp": alert.timestamp,
                    "correlation_id": alert.correlation_id,
                    "metadata": _json(alert.metadata),
                },
            )

    async def list_alerts(self, *, limit: int = 100) -> list[MonitoringAlert]:
        safe_limit = max(1, min(limit, 1000))
        async with self._database.session() as session:
            result = await session.execute(
                text(
                    """SELECT alert_id, severity, anomaly_type, source, message,
                              timestamp, correlation_id, metadata
                       FROM core.monitoring_alerts
                       ORDER BY timestamp DESC LIMIT :limit"""
                ),
                {"limit": safe_limit},
            )
            alerts = [
                MonitoringAlert(
                    alert_id=row[0], severity=row[1], anomaly_type=AnomalyType(row[2]),
                    source=row[3], message=row[4], timestamp=row[5],
                    correlation_id=row[6], metadata=row[7] or {},
                )
                for row in result.all()
            ]
            return list(reversed(alerts))


class PostgresChannelMessageStore:
    """Anti-rejeu durable des messages entrants de canaux."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    async def claim(self, dedupe_key: str, message: InboundChannelMessage) -> bool:
        async with self._database.session() as session:
            result = await session.execute(
                text(
                    """
                    INSERT INTO core.channel_messages
                      (dedupe_key, provider, channel, external_message_id,
                       sender, payload, received_at)
                    VALUES (:dedupe_key, :provider, :channel, :external_id,
                            :sender, CAST(:payload AS jsonb), now())
                    ON CONFLICT (dedupe_key) DO NOTHING
                    RETURNING dedupe_key
                    """
                ),
                {
                    "dedupe_key": dedupe_key,
                    "provider": message.provider,
                    "channel": message.channel,
                    "external_id": message.external_message_id,
                    "sender": message.sender,
                    "payload": _json(message.model_dump(mode="json")),
                },
            )
            return result.first() is not None


class PostgresIoTReadingStore:
    """Persiste les lectures IoT validées pour restaurer le contexte urbain."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    async def claim(self, reading: SensorReading) -> bool:
        async with self._database.session() as session:
            result = await session.execute(
                text(
                    """
                    INSERT INTO core.iot_readings
                      (reading_id, sensor_id, kind, value, unit, observed_at,
                       latitude, longitude, source, confidence, metadata)
                    VALUES (:reading_id, :sensor_id, :kind, :value, :unit, :observed_at,
                            :latitude, :longitude, :source, :confidence,
                            CAST(:metadata AS jsonb))
                    ON CONFLICT (reading_id) DO NOTHING
                    RETURNING reading_id
                    """
                ),
                {
                    "reading_id": reading.reading_id,
                    "sensor_id": reading.sensor_id,
                    "kind": reading.kind,
                    "value": reading.value,
                    "unit": reading.unit,
                    "observed_at": reading.observed_at,
                    "latitude": reading.latitude,
                    "longitude": reading.longitude,
                    "source": reading.source,
                    "confidence": reading.confidence,
                    "metadata": _json(reading.metadata),
                },
            )
            return result.first() is not None

    async def list_recent(self, *, limit: int = 1000) -> list[SensorReading]:
        safe_limit = max(1, min(limit, 5000))
        async with self._database.session() as session:
            result = await session.execute(
                text(
                    """SELECT reading_id, sensor_id, kind, value, unit, observed_at,
                              latitude, longitude, source, confidence, metadata
                       FROM core.iot_readings
                       ORDER BY observed_at DESC LIMIT :limit"""
                ),
                {"limit": safe_limit},
            )
            rows = [
                SensorReading(
                    reading_id=row[0], sensor_id=row[1], kind=row[2], value=row[3],
                    unit=row[4], observed_at=row[5], latitude=row[6], longitude=row[7],
                    source=row[8], confidence=row[9], metadata=row[10] or {},
                )
                for row in result.all()
            ]
            return list(reversed(rows))


def _json(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
