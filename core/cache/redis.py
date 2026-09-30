"""Stub Redis pour cache, sessions et état temps réel."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.database.config import RedisSettings


@dataclass
class RedisClient:
    """Client Redis minimal — implémentation réelle via redis.asyncio à brancher."""

    settings: RedisSettings = field(default_factory=RedisSettings)
    _connected: bool = field(default=False, init=False)

    @property
    def url(self) -> str:
        return self.settings.url

    @property
    def key_prefix(self) -> str:
        return self.settings.key_prefix

    def prefixed_key(self, key: str) -> str:
        return f"{self.key_prefix}{key}"

    async def connect(self) -> None:
        """Connexion Redis — stub, à implémenter avec redis.asyncio."""
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    async def get(self, key: str) -> Any | None:
        raise NotImplementedError("Brancher redis.asyncio pour activer le cache.")

    async def set(self, key: str, value: Any, ttl_seconds: int | None = None) -> None:
        raise NotImplementedError("Brancher redis.asyncio pour activer le cache.")

    async def delete(self, key: str) -> None:
        raise NotImplementedError("Brancher redis.asyncio pour activer le cache.")

    async def health_check(self) -> bool:
        return self._connected


redis_client = RedisClient()
