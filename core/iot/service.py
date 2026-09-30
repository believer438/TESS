"""Service d'ingestion IoT — validation, déduplication et signaux de veille."""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
import math
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, field_validator

from core.events.bus import AsyncEventBus, EventType, create_event_envelope


SensorKind = Literal["air_quality", "traffic", "temperature", "noise", "water", "crowd"]


class IoTReadingStore(Protocol):
    async def claim(self, reading: "SensorReading") -> bool: ...

    async def list_recent(self, *, limit: int = 1000) -> list["SensorReading"]: ...


class SensorReading(BaseModel):
    reading_id: str = Field(min_length=1, max_length=128)
    sensor_id: str = Field(min_length=1, max_length=128)
    kind: SensorKind
    value: float
    unit: str = Field(min_length=1, max_length=32)
    observed_at: datetime
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    source: str = Field(default="iot_gateway", min_length=1, max_length=128)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("observed_at")
    @classmethod
    def ensure_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("observed_at doit inclure un fuseau horaire")
        return value

    @field_validator("value")
    @classmethod
    def ensure_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("value doit être un nombre fini")
        return value


class IoTIngestionService:
    """Point d'accès unique pour les lectures capteurs et les anomalies."""

    def __init__(
        self,
        event_bus: AsyncEventBus,
        *,
        max_history: int = 1000,
        store: IoTReadingStore | None = None,
    ) -> None:
        self._event_bus = event_bus
        self._readings: deque[SensorReading] = deque(maxlen=max(1, max_history))
        self._seen: set[str] = set()
        self._store = store

    async def restore(self) -> None:
        """Recharge les dernières lectures après un redémarrage contrôlé."""
        if self._store is None:
            return
        readings = await self._store.list_recent(limit=self._readings.maxlen or 1000)
        self._readings.clear()
        self._readings.extend(readings)
        self._seen.update(reading.reading_id for reading in readings)

    async def ingest(self, reading: SensorReading) -> dict[str, Any]:
        if self._store is not None:
            claimed = await self._store.claim(reading)
            if not claimed:
                return {"accepted": True, "duplicate": True, "reading_id": reading.reading_id}
        else:
            if reading.reading_id in self._seen:
                return {"accepted": True, "duplicate": True, "reading_id": reading.reading_id}
            self._seen.add(reading.reading_id)
        self._seen.add(reading.reading_id)
        if len(self._seen) > 10000:
            self._seen = set(list(self._seen)[-5000:])
        self._readings.append(reading)

        correlation_id = f"corr_iot_{reading.reading_id}"
        await self._event_bus.publish(
            create_event_envelope(
                "iot.reading.received",
                "iot-ingestion-service",
                correlation_id,
                reading.model_dump(mode="json"),
            )
        )
        anomaly = self._detect_anomaly(reading)
        if anomaly is not None:
            severity, message = anomaly
            await self._event_bus.publish(
                create_event_envelope(
                    EventType.MONITORING_ALERT,
                    "iot-ingestion-service",
                    correlation_id,
                    {
                        "alert_id": f"alert_iot_{reading.reading_id}",
                        "severity": severity,
                        "anomaly_type": "suspicious_activity",
                        "message": message,
                        "metadata": {
                            "sensor_id": reading.sensor_id,
                            "kind": reading.kind,
                            "value": reading.value,
                            "unit": reading.unit,
                        },
                    },
                )
            )
        return {
            "accepted": True,
            "duplicate": False,
            "reading_id": reading.reading_id,
            "anomaly": anomaly is not None,
            "observed_at": reading.observed_at.isoformat(),
        }

    def recent(self, *, limit: int = 100) -> list[SensorReading]:
        safe_limit = max(1, min(limit, 1000))
        return list(self._readings)[-safe_limit:]

    def snapshot(self) -> dict[str, Any]:
        readings = self.recent(limit=1000)
        by_kind: dict[str, int] = {}
        for reading in readings:
            by_kind[reading.kind] = by_kind.get(reading.kind, 0) + 1
        return {
            "readings_total": len(readings),
            "by_kind": by_kind,
            "last_observed_at": readings[-1].observed_at.isoformat() if readings else None,
            "source_policy": "validated_iot_ingress",
            "checked_at": datetime.now(UTC).isoformat(),
        }

    @staticmethod
    def _detect_anomaly(reading: SensorReading) -> tuple[str, str] | None:
        thresholds = {
            "air_quality": 150.0,
            "temperature": 45.0,
            "noise": 100.0,
            "crowd": 1000.0,
        }
        threshold = thresholds.get(reading.kind)
        if threshold is not None and reading.value >= threshold:
            severity = "CRITICAL" if reading.value >= threshold * 1.5 else "WARNING"
            return severity, f"Signal IoT {reading.kind} élevé: {reading.value:g} {reading.unit}"
        return None
