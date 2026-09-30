from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from core.events.bus import AsyncEventBus, EventType
from core.iot.service import IoTIngestionService, SensorReading


def reading(reading_id: str, value: float) -> SensorReading:
    return SensorReading(
        reading_id=reading_id,
        sensor_id="goma-air-01",
        kind="air_quality",
        value=value,
        unit="AQI",
        observed_at=datetime.now(UTC),
        latitude=-1.68,
        longitude=29.23,
    )


class FakeIoTStore:
    def __init__(self) -> None:
        self.items: dict[str, SensorReading] = {}

    async def claim(self, item: SensorReading) -> bool:
        if item.reading_id in self.items:
            return False
        self.items[item.reading_id] = item
        return True

    async def list_recent(self, *, limit: int = 1000) -> list[SensorReading]:
        return list(self.items.values())[-limit:]


@pytest.mark.asyncio
async def test_iot_ingestion_deduplicates_and_detects_anomaly() -> None:
    bus = AsyncEventBus()
    events = []

    async def collect(event):
        events.append(event)

    bus.subscribe("*", collect)
    service = IoTIngestionService(bus)
    result = await service.ingest(reading("r-1", 180))
    duplicate = await service.ingest(reading("r-1", 180))
    assert result["anomaly"] is True
    assert duplicate["duplicate"] is True
    assert any(event.event_type == "iot.reading.received" for event in events)
    assert any(event.event_type == EventType.MONITORING_ALERT for event in events)
    assert service.snapshot()["readings_total"] == 1


def test_iot_reading_requires_timezone() -> None:
    with pytest.raises(ValidationError):
        SensorReading(
            reading_id="r-2",
            sensor_id="goma-air-01",
            kind="air_quality",
            value=10,
            unit="AQI",
            observed_at=datetime.now(),
        )


@pytest.mark.asyncio
async def test_iot_store_restores_readings_after_restart() -> None:
    store = FakeIoTStore()
    first = IoTIngestionService(AsyncEventBus(), store=store)
    await first.ingest(reading("persisted-1", 20))
    restarted = IoTIngestionService(AsyncEventBus(), store=store)
    await restarted.restore()
    assert restarted.snapshot()["readings_total"] == 1
    duplicate = await restarted.ingest(reading("persisted-1", 20))
    assert duplicate["duplicate"] is True
