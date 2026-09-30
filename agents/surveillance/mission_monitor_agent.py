"""MissionMonitorAgent — détection des missions bloquées et à risque."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.surveillance.models import MissionMonitorState
from core.events.bus import AsyncEventBus

_BLOCKED_STATUSES = frozenset({"WAITING_APPROVAL", "WAITING_EXTERNAL_SERVICE", "WAITING_HUMAN"})
_TIMEOUT_AFTER = timedelta(minutes=15)


@dataclass
class MissionMonitorAgent(BaseAgent):
    """Suit les états de mission sans prendre de décision d'exécution."""

    event_bus: AsyncEventBus | None = None
    _missions: dict[str, MissionMonitorState] = field(default_factory=dict)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="mission-monitor-agent",
            name="MissionMonitorAgent",
            domain="surveillance",
            description="Détecte les missions bloquées, expirées ou nécessitant une escalade.",
            permissions=["surveillance:read", "monitoring:missions"],
            tools=["mission_status", "blocked_missions", "timeout_risk"],
            scope=["surveillance", "missions"],
            can=["suivre l'état des missions", "signaler un blocage", "marquer une escalade"],
            cannot=["modifier une mission", "contourner les approbations"],
            priority_handling=["P0", "P1", "P2"],
            risk_level="MEDIUM",
            keywords=["mission", "bloqué", "timeout", "escalade"],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    def track_mission(
        self,
        mission_id: str,
        status: str,
        *,
        assigned_agents: list[str] | None = None,
        at: datetime | None = None,
    ) -> MissionMonitorState:
        now = at or datetime.now(timezone.utc)
        state = self._missions.get(mission_id)
        if state is None:
            state = MissionMonitorState(mission_id=mission_id, status=status, last_update=now)
            self._missions[mission_id] = state
        else:
            state.status = status
            state.last_update = now
            if assigned_agents:
                state.assigned_agents = list(assigned_agents)
        state.blocked = status in _BLOCKED_STATUSES
        state.timeout_risk = (
            state.blocked
            and state.last_update is not None
            and now - state.last_update > _TIMEOUT_AFTER
        )
        return state

    def mark_escalated(self, mission_id: str) -> MissionMonitorState | None:
        state = self._missions.get(mission_id)
        if state:
            state.escalated = True
        return state

    def remove_mission(self, mission_id: str) -> bool:
        """Retire une mission supprimée du registre de supervision en mémoire."""
        return self._missions.pop(mission_id, None) is not None

    def list_blocked(self) -> list[MissionMonitorState]:
        return [state for state in self._missions.values() if state.blocked]

    def list_timeout_risk(self) -> list[MissionMonitorState]:
        now = datetime.now(timezone.utc)
        for state in self._missions.values():
            state.timeout_risk = (
                state.blocked
                and state.last_update is not None
                and now - state.last_update > _TIMEOUT_AFTER
            )
        return [state for state in self._missions.values() if state.timeout_risk]

    def get_snapshot(self) -> dict[str, Any]:
        states = list(self._missions.values())
        self.list_timeout_risk()
        return {
            "total_tracked": len(states),
            "active": sum(1 for state in states if state.status not in {"COMPLETED", "FAILED", "CANCELLED"}),
            "blocked": len(self.list_blocked()),
            "timeout_risk": len(self.list_timeout_risk()),
            "escalated": sum(1 for state in states if state.escalated),
            "missions": [state.to_dict() for state in states],
        }

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message="État des missions disponible",
            output=self.get_snapshot(),
        )

    async def health(self) -> dict[str, str]:
        return {"status": "healthy", "details": "MissionMonitorAgent opérationnel"}
