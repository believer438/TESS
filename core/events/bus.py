"""Event Bus async — pub/sub parallèle, non-bloquant."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from enum import StrEnum
from itertools import count
from typing import Any, Awaitable, Literal, TypeVar
from uuid import uuid4

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel | dict[str, Any] | None)


class EventType(StrEnum):
    """Événements versionnés du système TESS."""

    MISSION_CREATED = "MISSION_CREATED"
    MISSION_UPDATED = "MISSION_UPDATED"
    MISSION_COMPLETED = "MISSION_COMPLETED"
    MISSION_FAILED = "MISSION_FAILED"
    MISSION_DELETED = "MISSION_DELETED"
    TASK_CREATED = "TASK_CREATED"
    TASK_ASSIGNED = "TASK_ASSIGNED"
    TASK_COMPLETED = "TASK_COMPLETED"
    TASK_FAILED = "TASK_FAILED"
    TASK_WAITING_EXTERNAL = "TASK_WAITING_EXTERNAL"
    TASK_EXTERNAL_RESULT_AVAILABLE = "TASK_EXTERNAL_RESULT_AVAILABLE"
    TASK_WAITING_APPROVAL = "TASK_WAITING_APPROVAL"
    AGENT_TASK = "AGENT_TASK"
    AGENT_RESULT = "AGENT_RESULT"
    AGENT_UNAVAILABLE = "AGENT_UNAVAILABLE"
    TOOL_EXECUTION_STARTED = "TOOL_EXECUTION_STARTED"
    TOOL_EXECUTION_FINISHED = "TOOL_EXECUTION_FINISHED"
    FIRE_DETECTED = "FIRE_DETECTED"
    EMERGENCY_CREATED = "EMERGENCY_CREATED"
    EMERGENCY_UPDATED = "EMERGENCY_UPDATED"
    INTENT_CLASSIFIED = "INTENT_CLASSIFIED"
    POLICY_EVALUATED = "POLICY_EVALUATED"
    ORCHESTRATOR_PHASE = "ORCHESTRATOR_PHASE"
    USER_CREATED = "USER_CREATED"
    LOCATION_UPDATED = "LOCATION_UPDATED"
    PAYMENT_REQUESTED = "PAYMENT_REQUESTED"
    CALL_STARTED = "CALL_STARTED"
    CALL_ENDED = "CALL_ENDED"
    SUPERVISOR_DECISION = "SUPERVISOR_DECISION"
    AUDIT_LOGGED = "AUDIT_LOGGED"
    MONITORING_ALERT = "MONITORING_ALERT"
    REMINDER_DUE = "REMINDER_DUE"
    REMINDER_CREATED = "REMINDER_CREATED"
    FOLLOW_UP_CREATED = "FOLLOW_UP_CREATED"
    FOLLOW_UP_TRIGGERED = "FOLLOW_UP_TRIGGERED"
    MEMORY_UPDATED = "MEMORY_UPDATED"
    MEMORY_DELETED = "MEMORY_DELETED"
    NOTIFICATION_CREATED = "NOTIFICATION_CREATED"
    CASE_CREATED = "CASE_CREATED"
    CASE_UPDATED = "CASE_UPDATED"
    CASE_STATUS_CHANGED = "CASE_STATUS_CHANGED"
    COMMUNICATION_STATUS_CHANGED = "COMMUNICATION_STATUS_CHANGED"
    COORDINATION_CONFIRMATION_REQUIRED = "COORDINATION_CONFIRMATION_REQUIRED"
    COORDINATION_STATUS_CHANGED = "COORDINATION_STATUS_CHANGED"
    LEARNING_FEEDBACK_SUBMITTED = "LEARNING_FEEDBACK_SUBMITTED"
    LEARNING_FEEDBACK_REVIEWED = "LEARNING_FEEDBACK_REVIEWED"
    LEARNING_KNOWLEDGE_PROMOTED = "LEARNING_KNOWLEDGE_PROMOTED"
    AGENT_HEALTH_UPDATE = "AGENT_HEALTH_UPDATE"
    SYSTEM_HEALTH_UPDATE = "SYSTEM_HEALTH_UPDATE"


class EventEnvelope(BaseModel):
    """Contrat d'événement versionné; seule la version explicitement supportée est acceptée."""

    event_id: str
    event_type: str
    version: Literal[1] = 1
    timestamp: str
    producer: str
    correlation_id: str
    causation_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


EventHandler = Callable[[EventEnvelope], Awaitable[None] | None]


class EventDeliveryError(RuntimeError):
    """One or more subscribers failed to handle an event."""

_event_counter = count(1)


def create_event_envelope(
    event_type: str | EventType,
    producer: str,
    correlation_id: str,
    payload: dict[str, Any] | None = None,
    causation_id: str | None = None,
    version: int = 1,
) -> EventEnvelope:
    """Crée un événement conforme au contrat TESS."""
    return EventEnvelope(
        event_id=f"evt_{uuid4().hex[:12]}",
        event_type=str(event_type),
        version=version,
        timestamp=datetime.now(timezone.utc).isoformat(),
        producer=producer,
        correlation_id=correlation_id,
        causation_id=causation_id,
        payload=payload or {},
    )


class AsyncEventBus:
    """
    Bus d'événements async — pattern observer avec exécution parallèle.

    Les handlers sont exécutés en parallèle et attendus par le publisher.
    En mode strict, une erreur est remontée après la fin des autres handlers.
    """

    def __init__(
        self,
        *,
        outbox_writer: Callable[[EventEnvelope], Awaitable[None]] | None = None,
        max_history: int = 10000,
    ) -> None:
        self._handlers: dict[str, set[EventHandler]] = defaultdict(set)
        self._history: list[EventEnvelope] = []
        self._history_ids: set[str] = set()
        self._lock = asyncio.Lock()
        self._outbox_writer = outbox_writer
        self._max_history = max(1, max_history)

    def set_outbox_writer(
        self, writer: Callable[[EventEnvelope], Awaitable[None]] | None
    ) -> None:
        """Configure la persistance avant publication (bootstrap uniquement)."""
        self._outbox_writer = writer

    async def publish(
        self, event: EventEnvelope, *, persist: bool = True, strict: bool = False
    ) -> None:
        """Publie un événement à tous les subscribers concernés en parallèle."""
        if persist and self._outbox_writer is not None:
            # L'outbox est écrit avant les effets de bord des subscribers.
            # Une panne DB bloque la livraison plutôt que de perdre l'événement.
            await self._outbox_writer(event)
        async with self._lock:
            if event.event_id not in self._history_ids:
                self._history.append(event)
                self._history_ids.add(event.event_id)
                if len(self._history) > self._max_history:
                    expired = self._history[:-self._max_history]
                    self._history_ids.difference_update(item.event_id for item in expired)
                    del self._history[:-self._max_history]

        handlers = list(self._handlers.get(event.event_type, set()))
        handlers.extend(self._handlers.get("*", set()))

        if not handlers:
            return

        async def _safe_call(handler: EventHandler) -> bool:
            try:
                result = handler(event)
                if inspect.isawaitable(result):
                    await result
                return True
            except Exception:
                logger.exception(
                    "Event handler failed for %s (event_id=%s)",
                    event.event_type,
                    event.event_id,
                )
                return False

        results = await asyncio.gather(*(_safe_call(h) for h in handlers))
        if strict and not all(results):
            raise EventDeliveryError(f"Échec de livraison à {results.count(False)} abonné(s)")

    def subscribe(self, event_type: str | EventType, handler: EventHandler) -> Callable[[], None]:
        """Enregistre un handler. Retourne une fonction de désabonnement."""
        key = str(event_type)
        self._handlers[key].add(handler)

        def unsubscribe() -> None:
            self._handlers[key].discard(handler)

        return unsubscribe

    def get_history(self, correlation_id: str | None = None) -> list[EventEnvelope]:
        """Retourne l'historique, optionnellement filtré par correlation_id."""
        if correlation_id is None:
            return list(self._history)
        return [e for e in self._history if e.correlation_id == correlation_id]

    def clear_history(self) -> None:
        """Efface l'historique (tests uniquement)."""
        self._history.clear()
        self._history_ids.clear()
