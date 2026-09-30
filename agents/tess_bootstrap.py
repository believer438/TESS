"""
Bootstrap TESS — agents domaine, tools, workflows et orchestrateur.

Usage (depuis T.E.S.S/) :
    PYTHONPATH=. python -c "from agents.tess_bootstrap import bootstrap_tess; ..."
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.adapters.core_adapter import register_domain_agents_in_core
from agents.base.registry import InMemoryAgentRegistry
from agents.bootstrap import CoreEmergencyBootstrap, bootstrap_all_agents
from core.events.bus import AsyncEventBus
from core.monitoring.service import MonitoringService
from core.orchestrator.orchestrator import TessOrchestrator, create_tess_core
from core.registry.agent_registry import AgentRegistry
from core.registry.platform import bootstrap_platform
from core.registry.tool_registry import InMemoryToolRegistry
from workflows.engine import WorkflowEngine


@dataclass
class TessBootstrap:
    """État initialisé au démarrage de l'API / orchestrateur."""

    agent_registry: InMemoryAgentRegistry
    tool_registry: InMemoryToolRegistry
    core_agent_registry: AgentRegistry
    orchestrator: TessOrchestrator
    workflow_engine: WorkflowEngine
    event_bus: AsyncEventBus
    agents_bootstrap: CoreEmergencyBootstrap = field(repr=False)
    monitoring: MonitoringService | None = None

    def agent_count(self) -> int:
        return len(self.agent_registry.list_definitions())

    def tool_count(self) -> int:
        return len(self.tool_registry.list())

    def summary(self) -> dict[str, Any]:
        return {
            "agents": self.agent_count(),
            "tools": self.tool_count(),
            "workflows": self.workflow_engine.list_workflows(),
            "domains": sorted({d.domain for d in self.agent_registry.list_definitions()}),
        }


def bootstrap_tess(
    *,
    existing: TessBootstrap | None = None,
) -> TessBootstrap:
    """
    Point d'entrée plug-and-play :
    1. bootstrap_all_agents() — Core + Urgence + 44 domaines (56 agents)
    2. Tools domaine (15) + connecteurs
    3. Orchestrateur Core + WorkflowEngine (registre partagé)
    """
    if existing is not None:
        return existing

    agents_boot = bootstrap_all_agents()
    agent_registry = agents_boot.agent_registry
    tool_registry = agents_boot.tool_registry
    event_bus = agents_boot.event_bus

    bootstrap_platform(tool_registry=tool_registry)

    core_registry = AgentRegistry()
    register_domain_agents_in_core(agent_registry, core_registry)

    orchestrator = create_tess_core(
        agent_registry=core_registry,
        bootstrap_integrations=False,
        tool_registry=tool_registry,
        workflow_agent_registry=agent_registry,
        event_bus=event_bus,
    )

    from agents.surveillance import create_surveillance_stack

    surveillance = create_surveillance_stack(
        event_bus=event_bus,
        supervisor=orchestrator.supervisor,
    )
    if agent_registry.get(surveillance.definition.id) is None:
        agent_registry.register(surveillance)

    monitoring = MonitoringService(event_bus=event_bus)
    monitoring.initialize(connect_service=None, db_available=False)
    monitoring.surveillance = surveillance

    return TessBootstrap(
        agent_registry=agent_registry,
        tool_registry=tool_registry,
        core_agent_registry=core_registry,
        orchestrator=orchestrator,
        workflow_engine=orchestrator.workflow_engine,
        event_bus=orchestrator.event_bus,
        monitoring=monitoring,
        agents_bootstrap=agents_boot,
    )


__all__ = ["TessBootstrap", "bootstrap_tess"]
