"""Context Agent — fusion et enrichissement du contexte session."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus


@dataclass
class ContextAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)
    _sessions: dict[str, dict[str, Any]] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="context-agent",
            name="Context Agent",
            domain="core",
            description="Gestion du contexte utilisateur, session et conversation.",
            permissions=["core:context"],
            tools=["merge_context", "get_session_context"],
            scope=["core", "context"],
            can=[
                "fusionner le contexte entrant avec la session",
                "enrichir avec domaine et risque",
                "exposer un snapshot de contexte",
            ],
            cannot=[
                "lire des bases externes",
                "modifier les permissions utilisateur",
                "persister au-delà de la session in-memory",
            ],
            keywords=["contexte", "session", "context"],
            risk_level="LOW",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        session_id = str(input.context.get("session_id", "default"))
        existing = self._sessions.get(session_id, {})
        merged = {
            **existing,
            **input.context,
            "last_intent": input.intent,
            "active_mission_id": input.mission_id,
            "message_count": existing.get("message_count", 0) + 1,
        }
        self._sessions[session_id] = merged

        output = {
            "session_id": session_id,
            "context_snapshot": merged,
            "mission_id": input.mission_id,
        }

        await self.emit(
            "agent.context.updated",
            input.correlation_id,
            {"session_id": session_id, "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message="Contexte session mis à jour.",
            output=output,
        )

    def get_context(self, session_id: str) -> dict[str, Any] | None:
        return self._sessions.get(session_id)
