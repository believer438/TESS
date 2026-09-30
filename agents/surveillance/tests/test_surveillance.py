"""Tests — couche Surveillance & Monitoring TESS."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from agents.base.agent import AgentHandleInput
from agents.core.supervisor import SupervisorAgent
from agents.surveillance import create_surveillance_stack
from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.monitoring.event_bridge import MonitoringEventBridge
from core.monitoring.metrics_store import MetricsStore
from core.monitoring.service import MonitoringService


@pytest.fixture
def event_bus() -> AsyncEventBus:
    return AsyncEventBus()


@pytest.fixture
def supervisor() -> SupervisorAgent:
    return SupervisorAgent()


@pytest.fixture
def surveillance(event_bus: AsyncEventBus, supervisor: SupervisorAgent):
    return create_surveillance_stack(event_bus, supervisor=supervisor)


@pytest.fixture
def monitoring(event_bus: AsyncEventBus, surveillance):
    service = MonitoringService(event_bus=event_bus, supervisor=SupervisorAgent())
    service.surveillance = surveillance
    service.bridge = MonitoringEventBridge(
        event_bus, surveillance, service.metrics_store, service.supervisor
    )
    return service


@pytest.mark.asyncio
async def test_health_monitor_metrics(surveillance):
    hm = surveillance.health_monitor
    hm.record_task_start("traffic-agent")
    hm.record_task_end("traffic-agent", success=True, latency_ms=42.0)
    hm.record_heartbeat("traffic-agent")

    metrics = hm.get_metrics("traffic-agent")
    assert metrics.agent_id == "traffic-agent"
    assert metrics.status == "ONLINE"
    assert metrics.active_tasks == 0
    assert metrics.latency_ms == 42.0


@pytest.mark.asyncio
async def test_health_monitor_offline_detection(surveillance):
    hm = surveillance.health_monitor
    stale = datetime.now(timezone.utc) - timedelta(seconds=200)
    hm.record_heartbeat("offline-agent", at=stale)

    metrics = hm.get_metrics("offline-agent")
    assert metrics.status == "OFFLINE"


@pytest.mark.asyncio
async def test_system_monitor_stub(surveillance):
    components = await surveillance.system_monitor.check_all()
    names = {c.name for c in components}
    assert "ai_service" in names
    assert "database" in names
    assert "redis" in names
    assert "connectors" in names


@pytest.mark.asyncio
async def test_mission_monitor_blocked(surveillance):
    mm = surveillance.mission_monitor
    state = mm.track_mission("mis_1", "WAITING_APPROVAL", assigned_agents=["planning-agent"])
    assert state.blocked is True
    assert len(mm.list_blocked()) == 1


@pytest.mark.asyncio
async def test_monitoring_event_bridge_removes_deleted_mission(event_bus, monitoring):
    monitoring.bridge.attach()
    monitoring.surveillance.mission_monitor.track_mission("mis_deleted", "RUNNING")

    await event_bus.publish(
        create_event_envelope(
            EventType.MISSION_DELETED,
            "mission-system",
            "corr_delete",
            {"mission_id": "mis_deleted"},
        )
    )

    snapshot = monitoring.surveillance.mission_monitor.get_snapshot()
    assert snapshot["total_tracked"] == 0


@pytest.mark.asyncio
async def test_security_monitor_unauthorized(surveillance):
    sm = surveillance.security_monitor
    event = sm.record_unauthorized("user_x", "/api/admin", details="Permission denied")
    assert event.severity == "CRITICAL"
    assert len(sm.list_critical()) == 1


@pytest.mark.asyncio
async def test_watchdog_patrol_publishes_critical(event_bus, surveillance):
    surveillance.security_monitor.record_unauthorized("attacker", "/api/secrets")
    alerts = await surveillance.watchdog.patrol("corr_test")
    critical = [a for a in alerts if a.severity == "CRITICAL"]
    assert len(critical) >= 1

    history = event_bus.get_history("corr_test")
    assert any(e.event_type == EventType.MONITORING_ALERT for e in history)


@pytest.mark.asyncio
async def test_surveillance_orchestrator_dashboard(surveillance):
    result = await surveillance.handle(
        AgentHandleInput(
            intent="dashboard monitoring",
            context={"action": "dashboard"},
            mission_id="mis_mon_1",
            correlation_id="corr_mon_1",
        )
    )
    assert result.status == "ACCEPTED"
    assert "agents" in result.output
    assert "system" in result.output
    assert "missions" in result.output


@pytest.mark.asyncio
async def test_monitoring_event_bridge_agent_task(event_bus, monitoring):
    monitoring.bridge.attach()

    await event_bus.publish(
        create_event_envelope(
            EventType.AGENT_TASK,
            "traffic-agent",
            "corr_bridge",
            {"agent_id": "traffic-agent"},
        )
    )
    metrics = monitoring.surveillance.health_monitor.get_metrics("traffic-agent")
    assert metrics.active_tasks >= 1


@pytest.mark.asyncio
async def test_monitoring_event_bridge_mission(event_bus, monitoring):
    monitoring.bridge.attach()

    await event_bus.publish(
        create_event_envelope(
            EventType.MISSION_UPDATED,
            "mission-system",
            "corr_mis",
            {"mission_id": "mis_blocked", "status": "WAITING_EXTERNAL_SERVICE"},
        )
    )
    blocked = monitoring.surveillance.mission_monitor.list_blocked()
    assert any(m.mission_id == "mis_blocked" for m in blocked)


@pytest.mark.asyncio
async def test_monitoring_service_patrol(monitoring):
    monitoring.surveillance.security_monitor.record_unauthorized("bad_actor", "/admin")
    alerts = await monitoring.patrol("corr_patrol")
    assert len(alerts) >= 1


@pytest.mark.asyncio
async def test_metrics_store(monitoring):
    hm = monitoring.surveillance.health_monitor
    hm.record_heartbeat("test-agent")
    metrics = hm.get_metrics("test-agent")
    await monitoring.metrics_store.upsert_agent_metrics(metrics)

    stored = await monitoring.metrics_store.get_agent_metrics("test-agent")
    assert stored is not None
    assert stored.agent_id == "test-agent"
