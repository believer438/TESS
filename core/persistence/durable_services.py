"""Stores PostgreSQL optionnels pour les services applicatifs.

Les services restent utilisables sans base en Phase 0, mais bootstrap_platform
branche ces stores quand PostgreSQL est disponible. Le payload JSON est la
représentation sérialisée du contrat Pydantic ; les colonnes d'index gardent
les requêtes d'appartenance et d'échéance efficaces.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import text

from core.database.connection import DatabaseManager
from core.learning.service import FeedbackEntry, PromotedKnowledge
from agents.surveillance.models import AnomalyType, MonitoringAlert
from core.communication.channels import InboundChannelMessage
from core.iot.service import SensorReading
from core.tasks.reminders import Reminder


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


def _json(value: dict[str, Any]) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
