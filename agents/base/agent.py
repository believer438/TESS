"""Interface plug-and-play pour les agents TESS."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from core.events.bus import AsyncEventBus

RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
AgentStatus = Literal["PLANNED", "ENABLED", "DISABLED", "MAINTENANCE"]

HandleStatus = Literal[
    "ACCEPTED", "REJECTED", "DELEGATED", "COMPLETED", "WAITING_USER", "UNAVAILABLE"
]


@dataclass(frozen=True)
class AgentDefinition:
    """Contrat déclaratif d'un agent — id, permissions, tools, scope, can/cannot."""

    id: str
    name: str
    domain: str
    description: str
    permissions: list[str]
    tools: list[str]
    scope: list[str]
    can: list[str]
    cannot: list[str]
    version: str = "0.1.0"
    priority_handling: list[str] = field(
        default_factory=lambda: ["P0", "P1", "P2", "P3", "P4"]
    )
    risk_level: RiskLevel = "LOW"
    status: AgentStatus = "ENABLED"
    has_mini_orchestrator: bool = False
    keywords: list[str] = field(default_factory=list)


@dataclass
class AgentHandleInput:
    intent: str
    context: dict[str, Any]
    mission_id: str
    correlation_id: str = "corr_default"


@dataclass
class AgentHandleResult:
    agent_id: str
    status: HandleStatus
    message: str
    delegated_to: list[str] | None = None
    output: dict[str, Any] | None = None


class AgentPlugin(Protocol):
    """Interface que chaque agent doit implémenter."""

    definition: AgentDefinition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult: ...
    async def health(self) -> dict[str, str]: ...


class BaseAgent(ABC):
    """Classe de base — accès Event Bus et helpers communs."""

    def __init__(self, event_bus: AsyncEventBus | None = None) -> None:
        self.event_bus = event_bus

    @property
    @abstractmethod
    def definition(self) -> AgentDefinition: ...

    @abstractmethod
    async def handle(self, input: AgentHandleInput) -> AgentHandleResult: ...

    async def health(self) -> dict[str, str]:
        return {"status": "healthy", "details": f"{self.definition.name} operational"}

    async def emit(
        self,
        event_type: str,
        correlation_id: str,
        payload: dict[str, Any],
        causation_id: str | None = None,
    ) -> str | None:
        if not self.event_bus:
            return None
        from core.events.bus import create_event_envelope

        event = create_event_envelope(
            event_type=event_type,
            producer=self.definition.id,
            correlation_id=correlation_id,
            payload=payload,
            causation_id=causation_id,
        )
        await self.event_bus.publish(event)
        return event.event_id
