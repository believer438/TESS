"""SurveillanceOrchestrator — mini-orchestrateur domaine surveillance."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.core.supervisor import SupervisorAgent
from agents.surveillance.health_monitor_agent import HealthMonitorAgent
from agents.surveillance.mission_monitor_agent import MissionMonitorAgent
from agents.surveillance.security_monitor_agent import SecurityMonitorAgent
from agents.surveillance.system_monitor_agent import SystemMonitorAgent
from agents.surveillance.watchdog_agent import WatchdogAgent
from core.events.bus import AsyncEventBus


@dataclass
class SurveillanceOrchestrator(BaseAgent):
    """Coordonne Health, System, Mission, Security monitors et Watchdog."""

    event_bus: AsyncEventBus | None = None
    supervisor: SupervisorAgent | None = None
    connect_service: Any | None = None
    db_available: bool = False
    _health: HealthMonitorAgent = field(init=False)
    _system: SystemMonitorAgent = field(init=False)
    _mission: MissionMonitorAgent = field(init=False)
    _security: SecurityMonitorAgent = field(init=False)
    _watchdog: WatchdogAgent = field(init=False)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._health = HealthMonitorAgent(event_bus=self.event_bus)
        self._system = SystemMonitorAgent(
            event_bus=self.event_bus,
            connect_service=self.connect_service,
            db_available=self.db_available,
        )
        self._mission = MissionMonitorAgent(event_bus=self.event_bus)
        self._security = SecurityMonitorAgent(event_bus=self.event_bus)
        self._watchdog = WatchdogAgent(
            event_bus=self.event_bus,
            supervisor=self.supervisor,
            health_monitor=self._health,
            system_monitor=self._system,
            mission_monitor=self._mission,
            security_monitor=self._security,
        )
        self._definition = AgentDefinition(
            id="surveillance-orchestrator",
            name="SurveillanceOrchestrator",
            domain="surveillance",
            description=(
                "Mini-orchestrateur domaine Surveillance & Monitoring — "
                "route vers Health, System, Mission, Security et Watchdog."
            ),
            permissions=["surveillance:*", "monitoring:*"],
            tools=["patrol", "dashboard_snapshot", "route_monitor"],
            scope=["surveillance"],
            can=[
                "router les requêtes de monitoring vers le bon agent",
                "produire un snapshot complet pour TESS Control Dashboard",
                "déclencher une patrouille Watchdog",
            ],
            cannot=[
                "modifier les missions ou agents sans SupervisorAgent",
                "désactiver les alertes CRITICAL",
            ],
            priority_handling=["P0", "P1", "P2"],
            risk_level="MEDIUM",
            has_mini_orchestrator=True,
            keywords=[
                "surveillance", "monitoring", "watchdog", "health", "dashboard", "sre",
            ],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    @property
    def health_monitor(self) -> HealthMonitorAgent:
        return self._health

    @property
    def system_monitor(self) -> SystemMonitorAgent:
        return self._system

    @property
    def mission_monitor(self) -> MissionMonitorAgent:
        return self._mission

    @property
    def security_monitor(self) -> SecurityMonitorAgent:
        return self._security

    @property
    def watchdog(self) -> WatchdogAgent:
        return self._watchdog

    async def dashboard_snapshot(self) -> dict[str, Any]:
        """Snapshot complet pour TESS Control Dashboard."""
        system_components = await self._system.check_all()
        return {
            "agents": [m.to_dict() for m in self._health.list_all_metrics()],
            "system": {
                "components": [c.to_dict() for c in system_components],
                "overall": self._system._overall_status(),
            },
            "missions": self._mission.get_snapshot(),
            "security": self._security.get_snapshot(),
            "alerts": [a.to_dict() for a in self._watchdog.alerts[-20:]],
        }

    def _route(self, intent: str) -> BaseAgent:
        lower = intent.lower()
        if any(k in lower for k in ("watchdog", "patrol", "anomal", "alerte")):
            return self._watchdog
        if any(k in lower for k in ("system", "database", "redis", "connecteur", "api")):
            return self._system
        if any(k in lower for k in ("mission", "bloqu", "timeout", "escala")):
            return self._mission
        if any(k in lower for k in ("security", "sécurité", "accès", "auth", "suspect")):
            return self._security
        return self._health

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = input.context.get("action", "")

        if action == "dashboard" or action == "snapshot":
            snapshot = await self.dashboard_snapshot()
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="ACCEPTED",
                message="Snapshot dashboard surveillance",
                output=snapshot,
            )

        if action == "patrol":
            alerts = await self._watchdog.patrol(input.correlation_id)
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="ACCEPTED",
                message=f"Patrouille — {len(alerts)} alerte(s)",
                output={"alerts": [a.to_dict() for a in alerts]},
            )

        target = self._route(input.intent)
        result = await target.handle(input)
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="DELEGATED",
            message=f"SurveillanceOrchestrator → {target.definition.name}",
            delegated_to=[target.definition.id],
            output={
                "orchestrator": self.definition.id,
                "selected_agent": target.definition.id,
                "sub_result": {
                    "status": result.status,
                    "message": result.message,
                    "output": result.output,
                },
            },
        )

    async def health(self) -> dict[str, str]:
        checks = [
            await self._health.health(),
            await self._system.health(),
            await self._mission.health(),
            await self._security.health(),
            await self._watchdog.health(),
        ]
        degraded = [c for c in checks if c.get("status") != "healthy"]
        if degraded:
            return {"status": "degraded", "details": f"{len(degraded)} sous-monitor(s) dégradé(s)"}
        return {"status": "healthy", "details": "SurveillanceOrchestrator — 5 monitors OK"}


def create_surveillance_stack(
    event_bus: AsyncEventBus | None = None,
    *,
    supervisor: SupervisorAgent | None = None,
    connect_service: Any | None = None,
    db_available: bool = False,
) -> SurveillanceOrchestrator:
    """Instancie la stack surveillance complète (Phase 0)."""
    return SurveillanceOrchestrator(
        event_bus=event_bus,
        supervisor=supervisor,
        connect_service=connect_service,
        db_available=db_available,
    )
