"""Bus agent-à-agent authentifié, borné et remplaçable par Redis/RabbitMQ.

Le bus local est volontairement déterministe pour le développement et les tests.
Il impose une identité par agent, des ACL de topics, une signature HMAC, une
protection anti-rejeu et une taille maximale de message. En production, la même
interface peut être reliée à un broker TLS avec ACL natives.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class SignedAgentMessage(BaseModel):
    message_id: str = Field(default_factory=lambda: f"msg_{uuid4().hex}")
    sender: str = Field(min_length=1, max_length=128)
    topic: str = Field(min_length=1, max_length=160)
    correlation_id: str = Field(min_length=1, max_length=128)
    payload: dict[str, Any] = Field(default_factory=dict)
    issued_at: float = Field(default_factory=time.time)
    signature: str = ""

    def signing_bytes(self) -> bytes:
        value = self.model_dump(exclude={"signature"}, mode="json")
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


@dataclass(frozen=True)
class _Identity:
    secret: bytes
    publish: frozenset[str]
    subscribe: frozenset[str]


Handler = Callable[[SignedAgentMessage], Awaitable[None] | None]


class SecureAgentBus:
    def __init__(self, *, max_message_bytes: int = 64_000, replay_ttl_seconds: int = 300) -> None:
        self.max_message_bytes = max_message_bytes
        self.replay_ttl_seconds = replay_ttl_seconds
        self._identities: dict[str, _Identity] = {}
        self._handlers: dict[str, list[tuple[str, Handler]]] = defaultdict(list)
        self._seen: dict[str, float] = {}
        self._lock = asyncio.Lock()

    def register_identity(self, agent_id: str, secret: str, *, publish: set[str] | None = None, subscribe: set[str] | None = None) -> None:
        if not secret or len(secret) < 16:
            raise ValueError("Chaque identité agent doit utiliser un secret d'au moins 16 caractères")
        if agent_id in self._identities:
            raise ValueError(f"Identité déjà enregistrée: {agent_id}")
        self._identities[agent_id] = _Identity(secret.encode(), frozenset(publish or {"*"}), frozenset(subscribe or {"*"}))

    def has_identity(self, agent_id: str) -> bool:
        return agent_id in self._identities

    def sign(self, message: SignedAgentMessage) -> SignedAgentMessage:
        identity = self._identities.get(message.sender)
        if identity is None:
            raise PermissionError("Identité agent inconnue")
        message.signature = hmac.new(identity.secret, message.signing_bytes(), hashlib.sha256).hexdigest()
        return message

    def subscribe(self, agent_id: str, topic: str, handler: Handler) -> Callable[[], None]:
        identity = self._identities.get(agent_id)
        if identity is None or not self._allowed(identity.subscribe, topic):
            raise PermissionError(f"{agent_id} ne peut pas consommer {topic}")
        self._handlers[topic].append((agent_id, handler))

        def unsubscribe() -> None:
            self._handlers[topic][:] = [(owner, cb) for owner, cb in self._handlers[topic] if cb is not handler]

        return unsubscribe

    async def publish(self, message: SignedAgentMessage) -> None:
        identity = self._identities.get(message.sender)
        if identity is None or not self._allowed(identity.publish, message.topic):
            raise PermissionError(f"{message.sender} ne peut pas publier {message.topic}")
        encoded = message.model_dump_json().encode()
        if len(encoded) > self.max_message_bytes:
            raise ValueError("Message agent trop volumineux")
        expected = hmac.new(identity.secret, message.signing_bytes(), hashlib.sha256).hexdigest()
        if not message.signature or not hmac.compare_digest(expected, message.signature):
            raise PermissionError("Signature de message invalide")
        now = time.time()
        async with self._lock:
            self._seen = {key: expiry for key, expiry in self._seen.items() if expiry > now}
            if message.message_id in self._seen:
                raise ValueError("Rejeu de message détecté")
            self._seen[message.message_id] = now + self.replay_ttl_seconds
        handlers = list(self._handlers.get(message.topic, [])) + list(self._handlers.get("*", []))
        for pattern, pattern_handlers in self._handlers.items():
            if pattern.endswith(".*") and message.topic.startswith(pattern[:-1]):
                handlers.extend(pattern_handlers)
        await asyncio.gather(*(self._invoke(handler, message) for _, handler in handlers))

    @staticmethod
    async def _invoke(handler: Handler, message: SignedAgentMessage) -> None:
        result = handler(message)
        if asyncio.iscoroutine(result):
            await result

    @staticmethod
    def _allowed(patterns: frozenset[str], topic: str) -> bool:
        return "*" in patterns or topic in patterns
