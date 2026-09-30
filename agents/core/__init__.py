"""Agents core — orchestration, supervision, sécurité."""

from __future__ import annotations

from core.events.event_bus import InMemoryEventBus

from agents.core.audit_agent import AuditAgent
from agents.core.context_agent import ContextAgent
from agents.core.memory_agent import MemoryAgent
from agents.core.planning_agent import PlanningAgent
from agents.core.reasoning_agent import ReasoningAgent
from agents.core.security_agent import SecurityAgent
from agents.core.supervisor import SupervisorAgent

__all__ = [
    "SupervisorAgent",
    "create_core_agents",
]


def create_core_agents(event_bus: InMemoryEventBus | None = None) -> list:
    """Instancie les agents Core Phase 0."""
    bus = event_bus or InMemoryEventBus()
    return [
        ReasoningAgent(event_bus=bus),
        PlanningAgent(event_bus=bus),
        ContextAgent(event_bus=bus),
        MemoryAgent(event_bus=bus),
        SecurityAgent(event_bus=bus),
        AuditAgent(event_bus=bus),
    ]
