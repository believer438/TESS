"""Supervisor Agent — surveillance, détection boucles/erreurs, escalade humaine."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4


class AgentHealth(StrEnum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    LOOP_DETECTED = "LOOP_DETECTED"
    ERROR_STORM = "ERROR_STORM"


class SupervisorAction(StrEnum):
    CONTINUE = "continue"
    REASSIGN = "reassign"
    PAUSE_AGENT = "pause_agent"
    HUMAN_ESCALATION = "human_escalation"


@dataclass(frozen=True, slots=True)
class AgentObservation:
    agent_id: str
    action: str
    tool_id: str | None
    success: bool
    timestamp: datetime
    mission_id: str | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class SupervisorDecision:
    action: SupervisorAction
    reason: str
    target_agent_id: str | None = None
    replacement_agent_id: str | None = None
    health: AgentHealth = AgentHealth.ONLINE
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentState:
    agent_id: str
    recent_actions: deque[str] = field(default_factory=lambda: deque(maxlen=20))
    recent_errors: deque[str] = field(default_factory=lambda: deque(maxlen=10))
    consecutive_errors: int = 0
    health: AgentHealth = AgentHealth.ONLINE
    paused: bool = False
    last_heartbeat: datetime | None = None


class SupervisorAgent:
    """Surveille les agents, détecte anomalies et déclenche escalades."""

    LOOP_WINDOW = 6
    LOOP_REPEAT_THRESHOLD = 4
    ERROR_STORM_THRESHOLD = 3
    HEARTBEAT_TIMEOUT_SECONDS = 120

    def __init__(
        self,
        *,
        fallback_agents: dict[str, str] | None = None,
    ) -> None:
        self._states: dict[str, AgentState] = {}
        self._fallback_agents = fallback_agents or {}
        self._escalation_log: list[SupervisorDecision] = []

    @property
    def escalation_log(self) -> list[SupervisorDecision]:
        return list(self._escalation_log)

    def observe(self, observation: AgentObservation) -> SupervisorDecision:
        state = self._states.setdefault(observation.agent_id, AgentState(agent_id=observation.agent_id))
        state.last_heartbeat = observation.timestamp
        state.recent_actions.append(observation.action)

        if not observation.success:
            state.recent_errors.append(observation.error or "unknown")
            state.consecutive_errors += 1
        else:
            state.consecutive_errors = 0

        if state.paused:
            return self._record(
                SupervisorDecision(
                    action=SupervisorAction.PAUSE_AGENT,
                    reason="Agent en pause — exécution bloquée",
                    target_agent_id=observation.agent_id,
                    health=state.health,
                )
            )

        loop_decision = self._detect_loop(state, observation)
        if loop_decision:
            return self._record(loop_decision)

        error_decision = self._detect_error_storm(state, observation)
        if error_decision:
            return self._record(error_decision)

        state.health = AgentHealth.ONLINE
        return SupervisorDecision(
            action=SupervisorAction.CONTINUE,
            reason="Exécution normale",
            target_agent_id=observation.agent_id,
            health=AgentHealth.ONLINE,
        )

    def heartbeat(self, agent_id: str, *, at: datetime | None = None) -> AgentHealth:
        now = at or datetime.now(timezone.utc)
        state = self._states.setdefault(agent_id, AgentState(agent_id=agent_id))
        state.last_heartbeat = now
        if state.health in {AgentHealth.OFFLINE, AgentHealth.LOOP_DETECTED}:
            return state.health
        state.health = AgentHealth.ONLINE
        return state.health

    def check_stale_agents(self, *, now: datetime | None = None) -> list[SupervisorDecision]:
        """Détecte les agents sans heartbeat récent."""
        current = now or datetime.now(timezone.utc)
        decisions: list[SupervisorDecision] = []
        for agent_id, state in self._states.items():
            if state.last_heartbeat is None:
                continue
            elapsed = (current - state.last_heartbeat).total_seconds()
            if elapsed > self.HEARTBEAT_TIMEOUT_SECONDS:
                state.health = AgentHealth.OFFLINE
                decision = SupervisorDecision(
                    action=SupervisorAction.REASSIGN,
                    reason=f"Agent offline — pas de heartbeat depuis {int(elapsed)}s",
                    target_agent_id=agent_id,
                    replacement_agent_id=self._fallback_agents.get(agent_id),
                    health=AgentHealth.OFFLINE,
                )
                decisions.append(self._record(decision))
        return decisions

    def escalate_to_human(
        self,
        *,
        agent_id: str,
        mission_id: str | None,
        reason: str,
    ) -> SupervisorDecision:
        decision = SupervisorDecision(
            action=SupervisorAction.HUMAN_ESCALATION,
            reason=reason,
            target_agent_id=agent_id,
            health=AgentHealth.ERROR_STORM,
            metadata={"mission_id": mission_id, "escalation_id": f"esc_{uuid4().hex}"},
        )
        state = self._states.setdefault(agent_id, AgentState(agent_id=agent_id))
        state.paused = True
        return self._record(decision)

    def get_agent_health(self, agent_id: str) -> AgentHealth:
        state = self._states.get(agent_id)
        # Un agent nouvellement enregistré n'est pas offline : il n'a
        # simplement pas encore émis son premier heartbeat. Le marquer
        # offline avant toute exécution bloquait les agents domaine à froid.
        if state is None:
            self.heartbeat(agent_id)
            return AgentHealth.ONLINE
        return state.health

    def _detect_loop(self, state: AgentState, observation: AgentObservation) -> SupervisorDecision | None:
        actions = list(state.recent_actions)
        if len(actions) < self.LOOP_WINDOW:
            return None
        window = actions[-self.LOOP_WINDOW :]
        if window.count(observation.action) >= self.LOOP_REPEAT_THRESHOLD:
            state.health = AgentHealth.LOOP_DETECTED
            state.paused = True
            return SupervisorDecision(
                action=SupervisorAction.HUMAN_ESCALATION,
                reason=f"Boucle détectée — action '{observation.action}' répétée {window.count(observation.action)} fois",
                target_agent_id=observation.agent_id,
                replacement_agent_id=self._fallback_agents.get(observation.agent_id),
                health=AgentHealth.LOOP_DETECTED,
                metadata={"mission_id": observation.mission_id, "pattern": observation.action},
            )
        return None

    def _detect_error_storm(
        self, state: AgentState, observation: AgentObservation
    ) -> SupervisorDecision | None:
        if state.consecutive_errors < self.ERROR_STORM_THRESHOLD:
            return None

        state.health = AgentHealth.ERROR_STORM
        reassign = self._fallback_agents.get(observation.agent_id)
        action = (
            SupervisorAction.REASSIGN
            if reassign
            else SupervisorAction.HUMAN_ESCALATION
        )
        return SupervisorDecision(
            action=action,
            reason=f"Tempête d'erreurs — {state.consecutive_errors} échecs consécutifs",
            target_agent_id=observation.agent_id,
            replacement_agent_id=reassign,
            health=AgentHealth.ERROR_STORM,
            metadata={"mission_id": observation.mission_id, "last_error": observation.error},
        )

    def _record(self, decision: SupervisorDecision) -> SupervisorDecision:
        if decision.action in {
            SupervisorAction.HUMAN_ESCALATION,
            SupervisorAction.REASSIGN,
            SupervisorAction.PAUSE_AGENT,
        }:
            self._escalation_log.append(decision)
        return decision
