"""Adaptateur agents/base → core/registry/agent_registry."""

from __future__ import annotations

from typing import Any

from agents.base.agent import AgentHandleInput as DomainHandleInput
from agents.base.agent import AgentPlugin as DomainAgentPlugin
from core.registry.agent_registry import AgentDefinition, AgentPlugin
from core.types.common import AgentHandleInput, AgentHandleResult, AgentStatus, RiskLevel
from core.registry.tool_registry import InMemoryToolRegistry


_STATUS_MAP: dict[str, AgentStatus] = {
    "ENABLED": AgentStatus.ONLINE,
    "DISABLED": AgentStatus.DISABLED,
    "MAINTENANCE": AgentStatus.MAINTENANCE,
    "PLANNED": AgentStatus.OFFLINE,
}


_HANDLE_STATUS_MAP: dict[str, str] = {
    "ACCEPTED": "COMPLETED",
    "DELEGATED": "COMPLETED",
    "REJECTED": "REJECTED",
}


class DomainAgentAdapter(AgentPlugin):
    """Encapsule un agent domaine pour l'orchestrateur Core."""

    def __init__(self, domain_agent: DomainAgentPlugin) -> None:
        self._agent = domain_agent
        definition = domain_agent.definition
        self._definition = AgentDefinition(
            agent_id=definition.id,
            name=definition.name,
            version=definition.version,
            description=definition.description,
            capabilities=list(definition.can),
            supported_domains=[definition.domain, *definition.scope],
            permissions=list(definition.permissions),
            tools=list(definition.tools),
            risk_level=RiskLevel(definition.risk_level),
            keywords=list(definition.keywords),
            status=_STATUS_MAP.get(definition.status, AgentStatus.ONLINE),
            metadata={
                "scope": definition.scope,
                "cannot": definition.cannot,
                "has_mini_orchestrator": definition.has_mini_orchestrator,
                "implemented": getattr(domain_agent, "implemented", True),
            },
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input_data: AgentHandleInput) -> AgentHandleResult:
        domain_input = DomainHandleInput(
            intent=input_data.intent,
            context=input_data.context,
            mission_id=input_data.mission_id,
            correlation_id=input_data.context.get("correlation_id", "corr_default"),
        )
        result = await self._agent.handle(domain_input)
        return AgentHandleResult(
            agent_id=result.agent_id,
            status=_HANDLE_STATUS_MAP.get(result.status, result.status),
            message=result.message,
            delegated_to=list(result.delegated_to or []),
            output=dict(result.output or {}),
        )

    def bind_tool_registry(self, registry: InMemoryToolRegistry) -> None:
        """Expose la dépendance de tools au Core sans contourner l'adaptateur."""
        bind = getattr(self._agent, "bind_tool_registry", None)
        if callable(bind):
            bind(registry)

    async def health(self) -> dict[str, Any]:
        return await self._agent.health()


def adapt_domain_agent(domain_agent: DomainAgentPlugin) -> DomainAgentAdapter:
    return DomainAgentAdapter(domain_agent)


# planning-agent : version orchestrateur (core/orchestrator) prioritaire sur agents/core
CORE_ORCHESTRATOR_OWNED_IDS = frozenset({"planning-agent"})


def register_domain_agents_in_core(
    domain_registry,
    core_registry,
) -> int:
    """Enregistre tous les agents domaine dans le registre Core (idempotent)."""
    registered = 0
    for plugin in domain_registry._agents.values():
        agent_id = plugin.definition.id
        if agent_id in CORE_ORCHESTRATOR_OWNED_IDS:
            continue
        if core_registry.get(agent_id) is not None:
            continue
        core_registry.register(adapt_domain_agent(plugin))
        registered += 1
    return registered
