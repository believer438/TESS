"""Pont SupervisorAgent ↔ Event Bus — surveillance boucles/erreurs."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone

from agents.core.supervisor import (
    AgentObservation,
    SupervisorAction,
    SupervisorAgent,
    SupervisorDecision,
)
from core.events.bus import AsyncEventBus, EventEnvelope, EventType, create_event_envelope

logger = logging.getLogger(__name__)


class SupervisorEventBridge:
    """Écoute AGENT_TASK / AGENT_RESULT et alimente le SupervisorAgent."""

    def __init__(
        self,
        event_bus: AsyncEventBus,
        supervisor: SupervisorAgent,
    ) -> None:
        self._event_bus = event_bus
        self._supervisor = supervisor
        self._unsubscribers: list[Callable[[], None]] = []
        self._decisions: list[SupervisorDecision] = []

    @property
    def supervisor(self) -> SupervisorAgent:
        return self._supervisor

    @property
    def decisions(self) -> list[SupervisorDecision]:
        return list(self._decisions)

    def attach(self) -> None:
        """Abonne le supervisor aux événements agent."""
        self._unsubscribers.append(
            self._event_bus.subscribe(EventType.AGENT_TASK, self._on_agent_task)
        )
        self._unsubscribers.append(
            self._event_bus.subscribe(EventType.AGENT_RESULT, self._on_agent_result)
        )

    def detach(self) -> None:
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()

    async def _on_agent_task(self, event: EventEnvelope) -> None:
        agent_id = event.payload.get("agent_id") or event.producer
        self._supervisor.heartbeat(agent_id)

    async def _on_agent_result(self, event: EventEnvelope) -> None:
        payload = event.payload
        agent_id = event.producer
        capability = payload.get("capability", "execute")
        success = payload.get("success", False)

        observation = AgentObservation(
            agent_id=agent_id,
            action=capability,
            tool_id=capability,
            success=success,
            timestamp=datetime.now(timezone.utc),
            mission_id=payload.get("mission_id"),
            error=payload.get("error"),
        )
        decision = self._supervisor.observe(observation)
        if decision.action != SupervisorAction.CONTINUE:
            self._decisions.append(decision)
            await self._publish_decision(decision, event.correlation_id, event.event_id)

    async def check_stale_and_publish(self, correlation_id: str) -> list[SupervisorDecision]:
        """Vérifie les heartbeats expirés et publie les décisions."""
        decisions = self._supervisor.check_stale_agents()
        for decision in decisions:
            self._decisions.append(decision)
            await self._publish_decision(decision, correlation_id)
        return decisions

    async def _publish_decision(
        self,
        decision: SupervisorDecision,
        correlation_id: str,
        causation_id: str | None = None,
    ) -> None:
        event = create_event_envelope(
            EventType.SUPERVISOR_DECISION,
            "supervisor-agent",
            correlation_id,
            {
                "action": decision.action.value,
                "reason": decision.reason,
                "target_agent_id": decision.target_agent_id,
                "replacement_agent_id": decision.replacement_agent_id,
                "health": decision.health.value,
                "metadata": decision.metadata,
            },
            causation_id,
        )
        await self._event_bus.publish(event)
        logger.info(
            "Supervisor decision: %s — %s (agent=%s)",
            decision.action.value,
            decision.reason,
            decision.target_agent_id,
        )
