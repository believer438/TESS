"""Agent Communication Bus — messages structurés TASK/RESULT."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import secrets
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from core.types.common import MissionPriority
from core.autonomy.secure_bus import SecureAgentBus, SignedAgentMessage
from core.security.input_safety import redact_secrets

logger = logging.getLogger(__name__)


class AgentMessageType(StrEnum):
    TASK = "TASK"
    RESULT = "RESULT"
    QUESTION = "QUESTION"
    PROPOSAL = "PROPOSAL"
    EVIDENCE = "EVIDENCE"
    REQUEST = "REQUEST"
    HANDOFF = "HANDOFF"
    ERROR = "ERROR"


class AgentMessage(BaseModel):
    """Message inter-agents structuré."""

    message_id: str = Field(default_factory=lambda: f"msg_{uuid4().hex[:12]}")
    message_type: AgentMessageType
    from_agent: str
    to_agent: str
    mission_id: str
    task_id: str | None = None
    priority: MissionPriority = MissionPriority.P3
    payload: dict[str, Any] = Field(default_factory=dict)
    natural_language: str | None = Field(default=None, max_length=4000)
    deadline_seconds: int | None = None
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    correlation_id: str = ""


AgentMessageHandler = Callable[[AgentMessage], Awaitable[None] | None]


class AgentCommunicationBus:
    """
    Bus de communication inter-agents.

    Transporte des messages TASK/RESULT structurés entre agents d'une même mission.
    Handlers exécutés en parallèle via asyncio.gather.
    """

    def __init__(
        self,
        secure_bus: SecureAgentBus | None = None,
        *,
        identity_secret: str | None = None,
    ) -> None:
        self._handlers: dict[str, set[AgentMessageHandler]] = defaultdict(set)
        self._history: list[AgentMessage] = []
        self._lock = asyncio.Lock()
        self._secure_bus = secure_bus
        self._identity_secret = identity_secret or os.getenv("TESS_AGENT_BUS_SECRET")
        if self._secure_bus is not None and not self._identity_secret:
            self._identity_secret = secrets.token_urlsafe(32)

    def register_agents(self, agent_ids: list[str]) -> None:
        """Provisionne les identités locales du bus sécurisé.

        Les secrets individuels sont dérivés du secret maître et ne sont jamais
        retournés dans les messages. Sans secret configuré, le bootstrap crée
        une identité éphémère mono-processus explicitement non adaptée au cluster.
        """
        if self._secure_bus is None or self._identity_secret is None:
            return
        for agent_id in {"tess-orchestrator", *agent_ids}:
            if self._secure_bus.has_identity(agent_id):
                continue
            derived = hashlib.sha256(f"{self._identity_secret}:{agent_id}".encode()).hexdigest()
            self._secure_bus.register_identity(agent_id, derived)

    async def send(self, message: AgentMessage) -> None:
        # Le dialogue inter-agents est utile pour le contexte, mais ne doit pas
        # devenir une fuite de secrets dans l'historique ou le broker.
        safe_message = message.model_copy(
            update={
                "payload": redact_secrets(message.payload),
                "natural_language": redact_secrets(message.natural_language),
            }
        )
        async with self._lock:
            self._history.append(safe_message)
        if self._secure_bus is not None:
            self.register_agents([safe_message.from_agent, safe_message.to_agent])
            signed = self._secure_bus.sign(
                SignedAgentMessage(
                    sender=safe_message.from_agent,
                    topic=f"agent.{safe_message.to_agent}",
                    correlation_id=safe_message.correlation_id or safe_message.mission_id,
                    payload=safe_message.model_dump(mode="json"),
                )
            )
            await self._secure_bus.publish(signed)
            return

        """Envoie un message aux handlers de l'agent destinataire et wildcard."""

        handlers = list(self._handlers.get(safe_message.to_agent, set()))
        handlers.extend(self._handlers.get("*", set()))

        if not handlers:
            logger.debug(
                "No handler for agent %s (message_type=%s)",
                message.to_agent,
                safe_message.message_type,
            )
            return

        async def _safe_call(handler: AgentMessageHandler) -> None:
            try:
                result = handler(safe_message)
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                logger.exception(
                    "Agent message handler failed: %s -> %s",
                    safe_message.from_agent,
                    safe_message.to_agent,
                )

        await asyncio.gather(*(_safe_call(h) for h in handlers))

    def subscribe(self, agent_id: str, handler: AgentMessageHandler) -> Callable[[], None]:
        """Enregistre un handler pour un agent. agent_id='*' pour tous."""
        self._handlers[agent_id].add(handler)
        secure_unsubscribe: Callable[[], None] | None = None
        if self._secure_bus is not None:
            self.register_agents([agent_id])

            async def _secure_handler(message: SignedAgentMessage) -> None:
                payload = dict(message.payload)
                awaitable = handler(AgentMessage.model_validate(payload))
                if asyncio.iscoroutine(awaitable):
                    await awaitable

            secure_unsubscribe = self._secure_bus.subscribe(
                agent_id,
                "agent.*" if agent_id == "*" else f"agent.{agent_id}",
                _secure_handler,
            )

        def unsubscribe() -> None:
            self._handlers[agent_id].discard(handler)
            if secure_unsubscribe:
                secure_unsubscribe()

        return unsubscribe

    async def send_task(
        self,
        from_agent: str,
        to_agent: str,
        mission_id: str,
        payload: dict[str, Any],
        *,
        task_id: str | None = None,
        priority: MissionPriority = MissionPriority.P3,
        correlation_id: str = "",
        natural_language: str | None = None,
    ) -> AgentMessage:
        """Helper — envoie un message TASK."""
        message = AgentMessage(
            message_type=AgentMessageType.TASK,
            from_agent=from_agent,
            to_agent=to_agent,
            mission_id=mission_id,
            task_id=task_id,
            priority=priority,
            payload=payload,
            natural_language=natural_language,
            correlation_id=correlation_id,
        )
        await self.send(message)
        return message

    async def send_result(
        self,
        from_agent: str,
        to_agent: str,
        mission_id: str,
        payload: dict[str, Any],
        *,
        task_id: str | None = None,
        correlation_id: str = "",
        natural_language: str | None = None,
    ) -> AgentMessage:
        """Helper — envoie un message RESULT."""
        message = AgentMessage(
            message_type=AgentMessageType.RESULT,
            from_agent=from_agent,
            to_agent=to_agent,
            mission_id=mission_id,
            task_id=task_id,
            payload=payload,
            natural_language=natural_language,
            correlation_id=correlation_id,
        )
        await self.send(message)
        return message

    async def send_question(
        self,
        from_agent: str,
        to_agent: str,
        mission_id: str,
        question: str,
        *,
        payload: dict[str, Any] | None = None,
        task_id: str | None = None,
        correlation_id: str = "",
    ) -> AgentMessage:
        """Pose une question naturelle tout en conservant un payload structuré."""
        message = AgentMessage(
            message_type=AgentMessageType.QUESTION,
            from_agent=from_agent,
            to_agent=to_agent,
            mission_id=mission_id,
            task_id=task_id,
            payload=payload or {},
            natural_language=question,
            correlation_id=correlation_id,
        )
        await self.send(message)
        return message

    async def send_handoff(
        self,
        from_agent: str,
        to_agent: str,
        mission_id: str,
        summary: str,
        *,
        payload: dict[str, Any] | None = None,
        task_id: str | None = None,
        priority: MissionPriority = MissionPriority.P3,
        correlation_id: str = "",
    ) -> AgentMessage:
        """Transfère une mission avec un résumé lisible et des données vérifiables."""
        message = AgentMessage(
            message_type=AgentMessageType.HANDOFF,
            from_agent=from_agent,
            to_agent=to_agent,
            mission_id=mission_id,
            task_id=task_id,
            priority=priority,
            payload=payload or {},
            natural_language=summary,
            correlation_id=correlation_id,
        )
        await self.send(message)
        return message

    def get_history(
        self,
        mission_id: str | None = None,
        agent_id: str | None = None,
    ) -> list[AgentMessage]:
        messages = list(self._history)
        if mission_id:
            messages = [m for m in messages if m.mission_id == mission_id]
        if agent_id:
            messages = [
                m for m in messages if m.from_agent == agent_id or m.to_agent == agent_id
            ]
        return messages
