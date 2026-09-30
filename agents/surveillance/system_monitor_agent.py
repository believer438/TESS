"""SystemMonitorAgent — santé DB, Redis, API, connecteurs (§78)."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.surveillance.models import ComponentStatus, SystemComponentHealth
from core.cache.redis import redis_client
from core.database import db_manager
from core.events.bus import AsyncEventBus


@dataclass
class SystemMonitorAgent(BaseAgent):
    """Surveille les composants infrastructure TESS."""

    event_bus: AsyncEventBus | None = None
    connect_service: Any | None = None
    db_available: bool = False
    _components: dict[str, SystemComponentHealth] = field(default_factory=dict)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="system-monitor-agent",
            name="SystemMonitorAgent",
            domain="surveillance",
            description=(
                "Surveille AI service, Database, Redis, Emergency API, connecteurs externes (§78)."
            ),
            permissions=["surveillance:read", "monitoring:system"],
            tools=["check_database", "check_redis", "check_connectors", "system_snapshot"],
            scope=["surveillance", "infrastructure"],
            can=[
                "vérifier la santé PostgreSQL et Redis",
                "contrôler l'état des connecteurs TESS Connect",
                "produire un snapshot système pour le dashboard",
            ],
            cannot=[
                "redémarrer des services infrastructure",
                "modifier la configuration runtime",
            ],
            priority_handling=["P0", "P1", "P2"],
            risk_level="MEDIUM",
            keywords=["system", "database", "redis", "api", "connecteur", "infrastructure"],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def check_all(self) -> list[SystemComponentHealth]:
        checks = await asyncio.gather(
            self._check_ai_service(),
            self._check_database(),
            self._check_redis(),
            self._check_connectors(),
            return_exceptions=True,
        )
        components: list[SystemComponentHealth] = []
        for result in checks:
            if isinstance(result, SystemComponentHealth):
                components.append(result)
                self._components[result.name] = result
            elif isinstance(result, Exception):
                comp = SystemComponentHealth(
                    name="unknown",
                    status="OFFLINE",
                    details=str(result),
                )
                components.append(comp)
        return components

    async def _check_ai_service(self) -> SystemComponentHealth:
        return SystemComponentHealth(
            name="ai_service",
            status="OK",
            latency_ms=1.0,
            details="Orchestrateur Core opérationnel (Phase 0 stub)",
        )

    async def _check_database(self) -> SystemComponentHealth:
        if not self.db_available:
            return SystemComponentHealth(
                name="database",
                status="DEGRADED",
                details="PostgreSQL non connecté — mode stub",
            )
        try:
            start = time.perf_counter()
            ok = await asyncio.wait_for(db_manager.health_check(), timeout=2.0)
            latency = (time.perf_counter() - start) * 1000
            return SystemComponentHealth(
                name="database",
                status="OK" if ok else "DEGRADED",
                latency_ms=latency,
                details="PostgreSQL connecté" if ok else "health_check échoué",
            )
        except Exception as exc:
            return SystemComponentHealth(
                name="database",
                status="OFFLINE",
                details=f"Erreur DB: {exc}",
            )

    async def _check_redis(self) -> SystemComponentHealth:
        try:
            if not redis_client._connected:
                await redis_client.connect()
            ok = await redis_client.health_check()
            return SystemComponentHealth(
                name="redis",
                status="OK" if ok else "DEGRADED",
                details="Redis stub connecté" if ok else "Redis indisponible",
            )
        except Exception as exc:
            return SystemComponentHealth(
                name="redis",
                status="DEGRADED",
                details=f"Redis stub: {exc}",
            )

    async def _check_connectors(self) -> SystemComponentHealth:
        if self.connect_service is None:
            return SystemComponentHealth(
                name="connectors",
                status="DEGRADED",
                details="TESS Connect non initialisé",
            )
        try:
            services = self.connect_service.list_available_services()
            count = len(services)
            degraded = sum(1 for s in services if getattr(s, "status", "OK") != "OK")
            status: ComponentStatus = "OK"
            if degraded == count and count > 0:
                status = "OFFLINE"
            elif degraded > 0:
                status = "DEGRADED"
            return SystemComponentHealth(
                name="connectors",
                status=status,
                details=f"{count} connecteur(s), {degraded} dégradé(s)",
            )
        except Exception as exc:
            return SystemComponentHealth(
                name="connectors",
                status="DEGRADED",
                details=f"Erreur connecteurs: {exc}",
            )

    def get_snapshot(self) -> dict[str, Any]:
        return {
            "components": [c.to_dict() for c in self._components.values()],
            "overall": self._overall_status(),
        }

    def _overall_status(self) -> ComponentStatus:
        if not self._components:
            return "OK"
        statuses = {c.status for c in self._components.values()}
        if "OFFLINE" in statuses:
            return "OFFLINE"
        if "DEGRADED" in statuses:
            return "DEGRADED"
        return "OK"

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        components = await self.check_all()
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=f"Snapshot système — {len(components)} composant(s)",
            output={
                "components": [c.to_dict() for c in components],
                "overall": self._overall_status(),
            },
        )

    async def health(self) -> dict[str, str]:
        overall = self._overall_status()
        if overall == "OK":
            return {"status": "healthy", "details": "SystemMonitorAgent — tous composants OK"}
        return {"status": "degraded", "details": f"État système: {overall}"}
