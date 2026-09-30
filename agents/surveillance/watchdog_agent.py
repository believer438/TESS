"""WatchdogAgent — surveille TOUS les agents, détecte anomalies, alertes CRITICAL."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.core.supervisor import AgentHealth, SupervisorAgent, SupervisorDecision
from agents.surveillance.health_monitor_agent import HealthMonitorAgent
from agents.surveillance.mission_monitor_agent import MissionMonitorAgent
from agents.surveillance.models import AnomalyType, MonitoringAlert
from agents.surveillance.security_monitor_agent import SecurityMonitorAgent
from agents.surveillance.system_monitor_agent import SystemMonitorAgent
from core.events.bus import AsyncEventBus


@dataclass
class WatchdogAgent(BaseAgent):
    """
    Agent central de surveillance — style Google SRE Watchdog.

    Agrège les monitors, consulte SupervisorAgent, émet alertes CRITICAL.
    """

    event_bus: AsyncEventBus | None = None
    supervisor: SupervisorAgent | None = None
    health_monitor: HealthMonitorAgent | None = None
    system_monitor: SystemMonitorAgent | None = None
    mission_monitor: MissionMonitorAgent | None = None
    security_monitor: SecurityMonitorAgent | None = None
    _alerts: list[MonitoringAlert] = field(default_factory=list)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="watchdog-agent",
            name="WatchdogAgent",
            domain="surveillance",
            description=(
                "Surveille tous les agents et composants TESS, détecte anomalies "
                "et publie alertes CRITICAL sur l'Event Bus."
            ),
            permissions=["surveillance:*", "monitoring:alert"],
            tools=["run_patrol", "list_alerts", "check_anomalies"],
            scope=["surveillance"],
            can=[
                "orchestrer une patrouille complète de surveillance",
                "détecter agents offline, surchargés, missions bloquées",
                "publier MONITORING_ALERT CRITICAL sur l'Event Bus",
                "consulter SupervisorAgent pour décisions d'escalade",
            ],
            cannot=[
                "modifier directement l'état des agents sans SupervisorAgent",
                "désactiver la sécurité ou les audits",
            ],
            priority_handling=["P0"],
            risk_level="HIGH",
            has_mini_orchestrator=False,
            keywords=["watchdog", "surveillance", "anomalie", "alerte", "patrol"],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    @property
    def alerts(self) -> list[MonitoringAlert]:
        return list(self._alerts)

    async def patrol(self, correlation_id: str = "corr_watchdog") -> list[MonitoringAlert]:
        """Exécute une patrouille complète et retourne les alertes détectées."""
        new_alerts: list[MonitoringAlert] = []

        if self.health_monitor:
            for metrics in self.health_monitor.list_all_metrics():
                if metrics.status == "OFFLINE":
                    new_alerts.append(
                        self._create_alert(
                            AnomalyType.AGENT_OFFLINE,
                            "CRITICAL",
                            f"Agent {metrics.agent_id} offline — {metrics.details}",
                            {"agent_id": metrics.agent_id},
                            correlation_id,
                        )
                    )
                elif metrics.status == "OVERLOADED":
                    new_alerts.append(
                        self._create_alert(
                            AnomalyType.AGENT_OVERLOADED,
                            "WARNING",
                            f"Agent {metrics.agent_id} surchargé — load={metrics.load:.0%}",
                            {"agent_id": metrics.agent_id, "load": metrics.load},
                            correlation_id,
                        )
                    )
                elif metrics.error_rate >= 0.3:
                    new_alerts.append(
                        self._create_alert(
                            AnomalyType.HIGH_ERROR_RATE,
                            "WARNING",
                            f"Agent {metrics.agent_id} — error_rate={metrics.error_rate:.0%}",
                            {"agent_id": metrics.agent_id, "error_rate": metrics.error_rate},
                            correlation_id,
                        )
                    )

        if self.system_monitor:
            components = await self.system_monitor.check_all()
            for comp in components:
                if comp.status in ("DEGRADED", "OFFLINE"):
                    severity = "CRITICAL" if comp.status == "OFFLINE" else "WARNING"
                    new_alerts.append(
                        self._create_alert(
                            AnomalyType.SYSTEM_DEGRADED,
                            severity,
                            f"Composant {comp.name} = {comp.status} — {comp.details}",
                            {"component": comp.name, "status": comp.status},
                            correlation_id,
                        )
                    )

        if self.mission_monitor:
            for mission in self.mission_monitor.list_blocked():
                new_alerts.append(
                    self._create_alert(
                        AnomalyType.MISSION_STUCK,
                        "WARNING",
                        f"Mission {mission.mission_id} bloquée — {mission.block_reason}",
                        {"mission_id": mission.mission_id, "status": mission.status},
                        correlation_id,
                    )
                )
            for mission in self.mission_monitor.list_timeout_risk():
                new_alerts.append(
                    self._create_alert(
                        AnomalyType.MISSION_TIMEOUT,
                        "CRITICAL",
                        f"Mission {mission.mission_id} — risque timeout",
                        {"mission_id": mission.mission_id},
                        correlation_id,
                    )
                )

        if self.security_monitor:
            for event in self.security_monitor.list_critical():
                anomaly = (
                    AnomalyType.UNAUTHORIZED_ACCESS
                    if event.event_type == "unauthorized_access"
                    else AnomalyType.SUSPICIOUS_ACTIVITY
                )
                new_alerts.append(
                    self._create_alert(
                        anomaly,
                        "CRITICAL",
                        event.details,
                        {"event_id": event.event_id, "actor_id": event.actor_id},
                        correlation_id,
                    )
                )

        if self.supervisor:
            stale_decisions = self.supervisor.check_stale_agents()
            for decision in stale_decisions:
                new_alerts.append(
                    self._supervisor_to_alert(decision, correlation_id)
                )

        for alert in new_alerts:
            self._alerts.append(alert)
            if alert.severity == "CRITICAL":
                await self._publish_critical_alert(alert)

        return new_alerts

    def _create_alert(
        self,
        anomaly_type: AnomalyType,
        severity: str,
        message: str,
        metadata: dict[str, Any],
        correlation_id: str,
    ) -> MonitoringAlert:
        from agents.surveillance.models import AlertSeverity

        sev: AlertSeverity = severity  # type: ignore[assignment]
        return MonitoringAlert(
            alert_id=f"alert_{uuid4().hex[:10]}",
            severity=sev,
            anomaly_type=anomaly_type,
            source=self.definition.id,
            message=message,
            timestamp=datetime.now(timezone.utc),
            correlation_id=correlation_id,
            metadata=metadata,
        )

    def _supervisor_to_alert(
        self, decision: SupervisorDecision, correlation_id: str
    ) -> MonitoringAlert:
        health_map = {
            AgentHealth.OFFLINE: AnomalyType.AGENT_OFFLINE,
            AgentHealth.LOOP_DETECTED: AnomalyType.SUSPICIOUS_ACTIVITY,
            AgentHealth.ERROR_STORM: AnomalyType.HIGH_ERROR_RATE,
        }
        anomaly = health_map.get(decision.health, AnomalyType.SUSPICIOUS_ACTIVITY)
        severity = "CRITICAL" if decision.health in {
            AgentHealth.OFFLINE,
            AgentHealth.ERROR_STORM,
        } else "WARNING"
        return self._create_alert(
            anomaly,
            severity,
            decision.reason,
            {
                "action": decision.action.value,
                "target_agent_id": decision.target_agent_id,
                "health": decision.health.value,
            },
            correlation_id,
        )

    async def _publish_critical_alert(self, alert: MonitoringAlert) -> None:
        await self.emit(
            "MONITORING_ALERT",
            alert.correlation_id,
            {
                "severity": alert.severity,
                "anomaly_type": alert.anomaly_type.value,
                "message": alert.message,
                "alert_id": alert.alert_id,
                "metadata": alert.metadata,
            },
        )

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = input.context.get("action", "patrol")
        correlation_id = input.correlation_id

        if action == "alerts":
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="ACCEPTED",
                message=f"{len(self._alerts)} alerte(s) enregistrée(s)",
                output={"alerts": [a.to_dict() for a in self._alerts[-50:]]},
            )

        alerts = await self.patrol(correlation_id)
        critical = sum(1 for a in alerts if a.severity == "CRITICAL")
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=f"Patrouille terminée — {len(alerts)} alerte(s), {critical} CRITICAL",
            output={
                "alerts": [a.to_dict() for a in alerts],
                "critical_count": critical,
            },
        )

    async def health(self) -> dict[str, str]:
        recent_critical = sum(
            1 for a in self._alerts[-20:]
            if a.severity == "CRITICAL"
        )
        if recent_critical > 0:
            return {
                "status": "degraded",
                "details": f"{recent_critical} alerte(s) CRITICAL récente(s)",
            }
        return {"status": "healthy", "details": "WatchdogAgent — patrouille active"}
