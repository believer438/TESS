"""Pont Event Bus ↔ Surveillance — alimente monitors et store."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone

from agents.core.supervisor import AgentObservation, SupervisorAction, SupervisorAgent
from agents.surveillance.orchestrator import SurveillanceOrchestrator
from core.events.bus import AsyncEventBus, EventEnvelope, EventType
from core.monitoring.metrics_store import MetricsStore
from core.orchestrator.supervisor_bridge import SupervisorEventBridge

logger = logging.getLogger(__name__)


class MonitoringEventBridge:
    """
    Écoute les événements TESS et alimente la stack surveillance.

    Intègre SupervisorAgent via SupervisorEventBridge pour cohérence SRE.
    """

    def __init__(
        self,
        event_bus: AsyncEventBus,
        surveillance: SurveillanceOrchestrator,
        metrics_store: MetricsStore,
        supervisor: SupervisorAgent | None = None,
    ) -> None:
        self._event_bus = event_bus
        self._surveillance = surveillance
        self._store = metrics_store
        self._supervisor = supervisor or SupervisorAgent()
        self._supervisor_bridge = SupervisorEventBridge(event_bus, self._supervisor)
        self._unsubscribers: list[Callable[[], None]] = []

    @property
    def supervisor(self) -> SupervisorAgent:
        return self._supervisor

    @property
    def supervisor_bridge(self) -> SupervisorEventBridge:
        return self._supervisor_bridge

    def attach(self) -> None:
        """Abonne tous les handlers de surveillance."""
        self._supervisor_bridge.attach()

        subs = [
            (EventType.AGENT_TASK, self._on_agent_task),
            (EventType.AGENT_RESULT, self._on_agent_result),
            (EventType.MISSION_CREATED, self._on_mission_event),
            (EventType.MISSION_UPDATED, self._on_mission_event),
            (EventType.MISSION_FAILED, self._on_mission_event),
            (EventType.MISSION_COMPLETED, self._on_mission_event),
            (EventType.MISSION_DELETED, self._on_mission_deleted),
            (EventType.SUPERVISOR_DECISION, self._on_supervisor_decision),
            (EventType.POLICY_EVALUATED, self._on_policy_evaluated),
            (EventType.AUDIT_LOGGED, self._on_audit_logged),
            (EventType.MONITORING_ALERT, self._on_monitoring_alert),
        ]
        for event_type, handler in subs:
            self._unsubscribers.append(self._event_bus.subscribe(event_type, handler))

    def detach(self) -> None:
        self._supervisor_bridge.detach()
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()

    async def _on_agent_task(self, event: EventEnvelope) -> None:
        agent_id = event.payload.get("agent_id") or event.producer
        self._surveillance.health_monitor.record_task_start(agent_id)
        self._surveillance.health_monitor.record_heartbeat(agent_id)
        await self._sync_agent_metrics(agent_id)

    async def _on_agent_result(self, event: EventEnvelope) -> None:
        payload = event.payload
        agent_id = event.producer
        success = payload.get("success", False)
        latency_ms = float(payload.get("latency_ms", 0.0))

        self._surveillance.health_monitor.record_task_end(
            agent_id, success=success, latency_ms=latency_ms
        )
        await self._sync_agent_metrics(agent_id)

    async def _on_mission_event(self, event: EventEnvelope) -> None:
        payload = event.payload
        mission_id = payload.get("mission_id") or event.correlation_id
        status = payload.get("status", "UNKNOWN")
        agents = payload.get("assigned_agents", [])
        self._surveillance.mission_monitor.track_mission(
            mission_id, status, assigned_agents=agents
        )

    async def _on_mission_deleted(self, event: EventEnvelope) -> None:
        mission_id = event.payload.get("mission_id")
        if mission_id:
            self._surveillance.mission_monitor.remove_mission(mission_id)

    async def _on_supervisor_decision(self, event: EventEnvelope) -> None:
        payload = event.payload
        if payload.get("action") in {
            SupervisorAction.HUMAN_ESCALATION.value,
            SupervisorAction.REASSIGN.value,
        }:
            mission_id = (payload.get("metadata") or {}).get("mission_id")
            if mission_id:
                self._surveillance.mission_monitor.mark_escalated(mission_id)

    async def _on_policy_evaluated(self, event: EventEnvelope) -> None:
        payload = event.payload
        if not payload.get("allowed", True):
            actor = payload.get("user_id") or payload.get("actor_id")
            resource = payload.get("resource", "unknown")
            self._surveillance.security_monitor.record_unauthorized(
                actor, resource, details=payload.get("reason", "Policy denied")
            )

    async def _on_audit_logged(self, event: EventEnvelope) -> None:
        payload = event.payload
        if payload.get("severity") == "CRITICAL" or payload.get("blocked"):
            self._surveillance.security_monitor.record_event(
                payload.get("action", "audit_event"),
                payload.get("resource", "unknown"),
                actor_id=payload.get("actor_id"),
                severity="CRITICAL" if payload.get("severity") == "CRITICAL" else "WARNING",
                details=payload.get("details", ""),
                blocked=bool(payload.get("blocked")),
            )

    async def _on_monitoring_alert(self, event: EventEnvelope) -> None:
        from agents.surveillance.models import AnomalyType, MonitoringAlert

        payload = event.payload
        alert = MonitoringAlert(
            alert_id=payload.get("alert_id", event.event_id),
            severity=payload.get("severity", "WARNING"),
            anomaly_type=AnomalyType(payload.get("anomaly_type", "suspicious_activity")),
            source=event.producer,
            message=payload.get("message", ""),
            timestamp=datetime.now(timezone.utc),
            correlation_id=event.correlation_id,
            metadata=payload.get("metadata", {}),
        )
        await self._store.add_alert(alert)

    async def _sync_agent_metrics(self, agent_id: str) -> None:
        metrics = self._surveillance.health_monitor.get_metrics(agent_id)
        await self._store.upsert_agent_metrics(metrics)

    async def sync_system_health(self) -> None:
        components = await self._surveillance.system_monitor.check_all()
        for comp in components:
            await self._store.upsert_system_component(comp)

    async def run_patrol(self, correlation_id: str = "corr_monitoring") -> list:
        alerts = await self._surveillance.watchdog.patrol(correlation_id)
        for alert in alerts:
            await self._store.add_alert(alert)
        await self.sync_system_health()
        for metrics in self._surveillance.health_monitor.list_all_metrics():
            await self._store.upsert_agent_metrics(metrics)
        return alerts

    def observe_agent_result(
        self,
        agent_id: str,
        action: str,
        *,
        success: bool,
        mission_id: str | None = None,
        error: str | None = None,
    ) -> None:
        """API synchrone pour alimenter SupervisorAgent depuis l'orchestrateur."""
        observation = AgentObservation(
            agent_id=agent_id,
            action=action,
            tool_id=action,
            success=success,
            timestamp=datetime.now(timezone.utc),
            mission_id=mission_id,
            error=error,
        )
        self._supervisor.observe(observation)
