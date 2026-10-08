"""Registre Core des agents TESS.

Ce registre est volontairement indépendant du registre des agents de domaine
(``agents.base``). Les adaptateurs de domaine implémentent ce contrat avant
d'être exposés à l'orchestrateur central.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

from core.types.common import (
    AgentHandleInput,
    AgentHandleResult,
    AgentStatus,
    RiskLevel,
)


@dataclass(frozen=True, slots=True)
class AgentDefinition:
    """Manifest normalisé consommé par le Core et l'API."""

    agent_id: str
    name: str
    version: str = "0.1.0"
    description: str = ""
    capabilities: list[str] = field(default_factory=list)
    supported_domains: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    keywords: list[str] = field(default_factory=list)
    status: AgentStatus = AgentStatus.ONLINE
    metadata: dict[str, Any] = field(default_factory=dict)


class AgentPlugin(Protocol):
    """Contrat minimal d'un agent branché au Core."""

    @property
    def definition(self) -> AgentDefinition: ...

    async def handle(self, input_data: AgentHandleInput) -> AgentHandleResult: ...

    async def health(self) -> dict[str, Any]: ...


class AgentRegistry:
    """Registre mémoire déterministe, idempotence contrôlée par l'appelant."""

    def __init__(self, agents: Iterable[AgentPlugin] | None = None) -> None:
        self._agents: dict[str, AgentPlugin] = {}
        for agent in agents or ():
            self.register(agent)

    def register(self, plugin: AgentPlugin) -> None:
        agent_id = plugin.definition.agent_id
        if not agent_id:
            raise ValueError("Un agent doit avoir un agent_id non vide")
        if agent_id in self._agents:
            raise ValueError(f"Agent déjà enregistré: {agent_id}")
        self._agents[agent_id] = plugin

    def unregister(self, agent_id: str) -> bool:
        return self._agents.pop(agent_id, None) is not None

    def get(self, agent_id: str) -> AgentPlugin | None:
        return self._agents.get(agent_id)

    def list_definitions(self) -> list[AgentDefinition]:
        return [agent.definition for agent in self._agents.values()]

    def list_available(self) -> list[AgentPlugin]:
        return [
            agent
            for agent in self._agents.values()
            if agent.definition.status in (AgentStatus.ONLINE, AgentStatus.DEGRADED)
        ]

    def find_by_domain(self, domain: str) -> list[AgentPlugin]:
        return [
            agent
            for agent in self.list_available()
            if domain in agent.definition.supported_domains
        ]

    def find_by_ids(self, agent_ids: Iterable[str]) -> list[AgentPlugin]:
        """Résout des identifiants déjà sélectionnés par le cerveau."""
        requested = {str(agent_id).strip() for agent_id in agent_ids if str(agent_id).strip()}
        return [
            agent
            for agent in self.list_available()
            if agent.definition.agent_id in requested
        ]

    def find_by_keyword(self, text: str) -> list[AgentPlugin]:
        """Compatibilité legacy : une phrase ne sélectionne plus d'agent."""
        del text
        return []

    def __len__(self) -> int:
        return len(self._agents)

    def __iter__(self):
        return iter(self._agents.values())
