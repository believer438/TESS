"""Store in-memory — métriques et alertes pour TESS Control Dashboard."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from agents.surveillance.models import AgentHealthMetrics, MonitoringAlert, SystemComponentHealth


class AlertStore(Protocol):
    async def add_alert(self, alert: MonitoringAlert) -> None: ...

    async def list_alerts(self, *, limit: int = 100) -> list[MonitoringAlert]: ...


@dataclass
class MetricsStore:
    """Registre des métriques; les alertes peuvent être durables via un adaptateur."""

    _agent_metrics: dict[str, AgentHealthMetrics] = field(default_factory=dict)
    _system_components: dict[str, SystemComponentHealth] = field(default_factory=dict)
    _alerts: list[MonitoringAlert] = field(default_factory=list)
    alert_store: AlertStore | None = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def upsert_agent_metrics(self, metrics: AgentHealthMetrics) -> None:
        async with self._lock:
            self._agent_metrics[metrics.agent_id] = metrics

    async def upsert_system_component(self, component: SystemComponentHealth) -> None:
        async with self._lock:
            self._system_components[component.name] = component

    async def add_alert(self, alert: MonitoringAlert) -> None:
        if self.alert_store is not None:
            await self.alert_store.add_alert(alert)
            return
        async with self._lock:
            self._alerts.append(alert)

    async def get_agent_metrics(self, agent_id: str) -> AgentHealthMetrics | None:
        return self._agent_metrics.get(agent_id)

    async def list_agent_metrics(self) -> list[AgentHealthMetrics]:
        return list(self._agent_metrics.values())

    async def list_system_components(self) -> list[SystemComponentHealth]:
        return list(self._system_components.values())

    async def list_alerts(self, *, limit: int = 100) -> list[MonitoringAlert]:
        if self.alert_store is not None:
            return await self.alert_store.list_alerts(limit=limit)
        return self._alerts[-limit:]

    async def list_critical_alerts(self) -> list[MonitoringAlert]:
        return [a for a in await self.list_alerts(limit=10000) if a.severity == "CRITICAL"]

    async def summary(self) -> dict[str, Any]:
        agents = list(self._agent_metrics.values())
        alerts = await self.list_alerts(limit=10000)
        return {
            "agents_total": len(agents),
            "agents_online": sum(1 for a in agents if a.status == "ONLINE"),
            "agents_degraded": sum(1 for a in agents if a.status == "DEGRADED"),
            "agents_offline": sum(1 for a in agents if a.status == "OFFLINE"),
            "alerts_total": len(alerts),
            "alerts_critical": len([a for a in alerts if a.severity == "CRITICAL"]),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
