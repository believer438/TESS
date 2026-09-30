"""MonitoringService — façade surveillance pour API et bootstrap."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from agents.core.supervisor import SupervisorAgent
from agents.surveillance.orchestrator import SurveillanceOrchestrator, create_surveillance_stack
from core.events.bus import AsyncEventBus
from core.monitoring.event_bridge import MonitoringEventBridge
from core.monitoring.metrics_store import MetricsStore
from core.tasks.reminders import ReminderService

logger = logging.getLogger(__name__)


@dataclass
class MonitoringService:
    """Service central de surveillance TESS — Phase 0."""

    event_bus: AsyncEventBus
    supervisor: SupervisorAgent = field(default_factory=SupervisorAgent)
    metrics_store: MetricsStore = field(default_factory=MetricsStore)
    surveillance: SurveillanceOrchestrator | None = None
    bridge: MonitoringEventBridge | None = None
    reminders: ReminderService | None = None
    _attached: bool = field(default=False, init=False)

    def initialize(
        self,
        *,
        connect_service: Any | None = None,
        db_available: bool = False,
    ) -> None:
        self.surveillance = create_surveillance_stack(
            self.event_bus,
            supervisor=self.supervisor,
            connect_service=connect_service,
            db_available=db_available,
        )
        self.bridge = MonitoringEventBridge(
            self.event_bus,
            self.surveillance,
            self.metrics_store,
            self.supervisor,
        )

    def attach(self) -> None:
        if self.bridge and not self._attached:
            self.bridge.attach()
            self._attached = True
            logger.info("MonitoringEventBridge attaché — surveillance active")

    def detach(self) -> None:
        if self.bridge and self._attached:
            self.bridge.detach()
            self._attached = False

    async def patrol(self, correlation_id: str = "corr_monitoring") -> list:
        if not self.bridge:
            return []
        alerts = await self.bridge.run_patrol(correlation_id)
        if self.reminders is not None:
            await self.reminders.tick()
        return alerts

    async def dashboard_snapshot(self) -> dict[str, Any]:
        if not self.surveillance:
            return {"error": "Surveillance non initialisée"}
        snapshot = await self.surveillance.dashboard_snapshot()
        snapshot["checked_at"] = datetime.now(timezone.utc).isoformat()
        return snapshot

    async def agents_health(self) -> dict[str, Any]:
        if not self.surveillance:
            return {"agents": [], "total": 0}
        metrics = self.surveillance.health_monitor.list_all_metrics()
        return {
            "agents": [m.to_dict() for m in metrics],
            "total": len(metrics),
            "online": sum(1 for m in metrics if m.status == "ONLINE"),
            "degraded": sum(1 for m in metrics if m.status == "DEGRADED"),
            "offline": sum(1 for m in metrics if m.status in ("OFFLINE", "OVERLOADED")),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    async def system_health(self) -> dict[str, Any]:
        if not self.surveillance:
            return {"components": [], "overall": "OK"}
        components = await self.surveillance.system_monitor.check_all()
        return {
            "components": [c.to_dict() for c in components],
            "overall": self.surveillance.system_monitor._overall_status(),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    async def missions_status(self) -> dict[str, Any]:
        if not self.surveillance:
            return {"total_tracked": 0, "missions": []}
        snapshot = self.surveillance.mission_monitor.get_snapshot()
        snapshot["checked_at"] = datetime.now(timezone.utc).isoformat()
        return snapshot

    async def security_status(self) -> dict[str, Any]:
        if not self.surveillance:
            return {"total_events": 0, "recent": []}
        snapshot = self.surveillance.security_monitor.get_snapshot()
        snapshot["checked_at"] = datetime.now(timezone.utc).isoformat()
        return snapshot

    async def list_alerts(self, limit: int = 50) -> dict[str, Any]:
        alerts = await self.metrics_store.list_alerts(limit=limit)
        if self.surveillance:
            alerts = alerts or self.surveillance.watchdog.alerts[-limit:]
        return {
            "alerts": [a.to_dict() for a in alerts],
            "critical_count": sum(1 for a in alerts if a.severity == "CRITICAL"),
            "total": len(alerts),
        }

    async def health(self) -> dict[str, str]:
        if not self.surveillance:
            return {"status": "degraded", "details": "MonitoringService non initialisé"}
        return await self.surveillance.health()
