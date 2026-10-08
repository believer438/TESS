"""Registre agents Python — découverte par domaine et mots-clés."""

from __future__ import annotations

from agents.base.agent import AgentDefinition, AgentPlugin


class AgentRegistry:
    def register(self, plugin: AgentPlugin) -> None: ...
    def unregister(self, agent_id: str) -> bool: ...
    def get(self, agent_id: str) -> AgentPlugin | None: ...
    def list_definitions(self) -> list[AgentDefinition]: ...
    def find_by_domain(self, domain: str) -> list[AgentPlugin]: ...
    def find_by_ids(self, agent_ids: list[str]) -> list[AgentPlugin]: ...
    def find_by_keyword(self, text: str) -> list[AgentPlugin]: ...


class InMemoryAgentRegistry(AgentRegistry):
    def __init__(self) -> None:
        self._agents: dict[str, AgentPlugin] = {}

    def register(self, plugin: AgentPlugin) -> None:
        agent_id = plugin.definition.id
        if agent_id in self._agents:
            raise ValueError(f"Agent already registered: {agent_id}")
        self._agents[agent_id] = plugin

    def unregister(self, agent_id: str) -> bool:
        return self._agents.pop(agent_id, None) is not None

    def get(self, agent_id: str) -> AgentPlugin | None:
        return self._agents.get(agent_id)

    def list_definitions(self) -> list[AgentDefinition]:
        return [p.definition for p in self._agents.values()]

    def find_by_domain(self, domain: str) -> list[AgentPlugin]:
        return [
            p
            for p in self._agents.values()
            if p.definition.domain == domain and p.definition.status == "ENABLED"
        ]

    def find_by_ids(self, agent_ids: list[str]) -> list[AgentPlugin]:
        requested = {str(agent_id).strip() for agent_id in agent_ids if str(agent_id).strip()}
        return [
            plugin
            for plugin in self._agents.values()
            if plugin.definition.status == "ENABLED"
            and plugin.definition.id in requested
        ]

    def find_by_keyword(self, text: str) -> list[AgentPlugin]:
        del text
        return []
