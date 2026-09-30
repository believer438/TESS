"""
TESS Core — Event Bus, Orchestrator, Mission System.

Les imports lourds (orchestrateur) sont lazy pour éviter les cycles avec agents/.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.mission.system import MissionSystem, risk_to_priority
from core.registry.agent_registry import AgentDefinition, AgentPlugin, AgentRegistry

if TYPE_CHECKING:
    from core.orchestrator.orchestrator import ProcessMessageInput, TessOrchestrator
    from core.orchestrator.planning_agent import PlanningAgent

__all__ = [
    "AgentDefinition",
    "AgentPlugin",
    "AgentRegistry",
    "AsyncEventBus",
    "EventType",
    "MissionSystem",
    "PlanningAgent",
    "ProcessMessageInput",
    "TessOrchestrator",
    "create_event_envelope",
    "create_tess_core",
    "risk_to_priority",
]


def __getattr__(name: str):
    if name == "create_tess_core":
        from core.orchestrator.orchestrator import create_tess_core

        return create_tess_core
    if name == "TessOrchestrator":
        from core.orchestrator.orchestrator import TessOrchestrator

        return TessOrchestrator
    if name == "ProcessMessageInput":
        from core.orchestrator.orchestrator import ProcessMessageInput

        return ProcessMessageInput
    if name == "PlanningAgent":
        from core.orchestrator.planning_agent import PlanningAgent

        return PlanningAgent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
