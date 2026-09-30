"""HealthMonitorAgent — métriques d'exécution et heartbeats des agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.surveillance.models import AgentHealthMetrics
from core.events.bus import AsyncEventBus

_HEARTBEAT_TIMEOUT = timedelta(seconds=120)


@dataclass
class HealthMonitorAgent(BaseAgent):
    """Conserve une vue locale et non sensible de la santé des agents."""

    event_bus: AsyncEventBus | None = None
    _metrics: dict[str, AgentHealthMetrics] = field(default_factory=dict)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="health-monitor-agent",
            name="HealthMonitorAgent",
            domain="surveillance",
            description="Suit les heartbeats, charges, latences et erreurs des agents.",
            permissions=["surveillance:read", "monitoring:health"],
            tools=["agent_health", "record_heartbeat", "agent_metrics"],
            scope=["surveillance", "agents"],
            can=["mesurer l'état d'un agent", "détecter un heartbeat expiré"],
            cannot=["modifier un agent", "exposer des données utilisateur"],
            priority_handling=["P0", "P1", "P2"],
            risk_level="LOW",
            keywords=["health", "heartbeat", "santé", "agent status"],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    def _get_or_create(self, agent_id: str) -> AgentHealthMetrics:
        return self._metrics.setdefault(
            agent_id,
            AgentHealthMetrics(agent_id=agent_id, last_heartbeat=datetime.now(timezone.utc)),
        )

    def _refresh_status(self, metrics: AgentHealthMetrics) -> AgentHealthMetrics:
        now = datetime.now(timezone.utc)
        if metrics.last_heartbeat is None or now - metrics.last_heartbeat > _HEARTBEAT_TIMEOUT:
            metrics.status = "OFFLINE"
        elif metrics.load >= 0.9:
            metrics.status = "OVERLOADED"
        elif metrics.error_rate >= 0.3:
            metrics.status = "DEGRADED"
        else:
            metrics.status = "ONLINE"
        return metrics

    def record_heartbeat(
        self, agent_id: str, *, at: datetime | None = None
    ) -> AgentHealthMetrics:
        metrics = self._get_or_create(agent_id)
        metrics.last_heartbeat = at or datetime.now(timezone.utc)
        return self._refresh_status(metrics)

    def record_task_start(self, agent_id: str) -> AgentHealthMetrics:
        metrics = self.record_heartbeat(agent_id)
        metrics.active_tasks += 1
        metrics.load = min(1.0, metrics.active_tasks / 10)
        return self._refresh_status(metrics)

    def record_task_end(
        self,
        agent_id: str,
        *,
        success: bool,
        latency_ms: float = 0.0,
    ) -> AgentHealthMetrics:
        metrics = self.record_heartbeat(agent_id)
        metrics.active_tasks = max(0, metrics.active_tasks - 1)
        metrics.load = min(1.0, metrics.active_tasks / 10)
        metrics.latency_ms = max(0.0, latency_ms)
        if success:
            metrics.error_rate = max(0.0, metrics.error_rate * 0.9)
        else:
            metrics.error_rate = min(1.0, metrics.error_rate * 0.9 + 0.1)
        return self._refresh_status(metrics)

    def get_metrics(self, agent_id: str) -> AgentHealthMetrics:
        return self._refresh_status(self._get_or_create(agent_id))

    def list_all_metrics(self) -> list[AgentHealthMetrics]:
        return [self._refresh_status(metrics) for metrics in self._metrics.values()]

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        agent_id = input.context.get("agent_id")
        metrics = self.get_metrics(str(agent_id)) if agent_id else self.list_all_metrics()
        output = (
            metrics.to_dict()
            if isinstance(metrics, AgentHealthMetrics)
            else {"agents": [item.to_dict() for item in metrics]}
        )
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message="Métriques de santé disponibles",
            output=output,
        )

    async def health(self) -> dict[str, str]:
        offline = sum(1 for item in self.list_all_metrics() if item.status == "OFFLINE")
        if offline:
            return {"status": "degraded", "details": f"{offline} agent(s) offline"}
        return {"status": "healthy", "details": "HealthMonitorAgent opérationnel"}