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
from agents.bootstrap import CoreEmergencyBootstrap, bootstrap_canonical_agents
from agents.extensions import register_agent_extensions, register_task_verifier_extensions
from core.events.bus import AsyncEventBus
from core.config import get_settings
from core.autonomy.gatekeeper import AutonomyGatekeeper
from core.autonomy.models import AutonomyBudget
from core.intelligence.base import LLMProvider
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
        definitions = self.agent_registry.list_definitions()
        tool_coverage = {}
        for definition in definitions:
            registered = [
                tool_id for tool_id in definition.tools
                if self.tool_registry.get(tool_id) is not None
            ]
            tool_coverage[definition.id] = {
                "registered": registered,
                "missing": [tool_id for tool_id in definition.tools if tool_id not in registered],
            }
        return {
            "agents": self.agent_count(),
            "agent_ids": sorted(definition.id for definition in definitions),
            "tools": self.tool_count(),
            "agent_tool_coverage": tool_coverage,
            "workflows": self.workflow_engine.list_workflows(),
            "domains": sorted({definition.domain for definition in definitions}),
            "task_verifiers": list(self.orchestrator.task_reconciler.registered_capabilities),
        }


def bootstrap_tess(
    *,
    existing: TessBootstrap | None = None,
    llm_provider: LLMProvider | None = None,
    gatekeeper: AutonomyGatekeeper | None = None,
    autonomy_budget: AutonomyBudget | None = None,
) -> TessBootstrap:
    """
    Point d'entrée plug-and-play :
    1. bootstrap_canonical_agents() — agents métier spécialisés, dont l'appel
    2. Tools autorisés + connecteurs
    3. Orchestrateur Core + WorkflowEngine (registre partagé)
    """
    if existing is not None:
        return existing

    agents_boot = bootstrap_canonical_agents()
    agent_registry = agents_boot.agent_registry
    tool_registry = agents_boot.tool_registry
    event_bus = agents_boot.event_bus

    bootstrap_platform(tool_registry=tool_registry, include_domain_tools=False)
    plugin_modules = get_settings().platform.agent_plugin_modules
    register_agent_extensions(
        plugin_modules,
        agent_registry=agent_registry,
        tool_registry=tool_registry,
        event_bus=event_bus,
    )

    core_registry = AgentRegistry()
    register_domain_agents_in_core(agent_registry, core_registry)

    orchestrator = create_tess_core(
        agent_registry=core_registry,
        bootstrap_integrations=False,
        tool_registry=tool_registry,
        workflow_agent_registry=agent_registry,
        event_bus=event_bus,
        llm_provider=llm_provider,
        gatekeeper=gatekeeper,
        autonomy_budget=autonomy_budget,
    )
    register_task_verifier_extensions(
        plugin_modules,
        task_reconciler=orchestrator.task_reconciler,
    )

    monitoring = MonitoringService(event_bus=event_bus)
    monitoring.initialize(connect_service=None, db_available=False)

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
