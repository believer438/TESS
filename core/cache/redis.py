"""Client Redis asynchrone pour cache et état temporaire."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from redis.asyncio import Redis, from_url
from redis.exceptions import RedisError

from core.database.config import RedisSettings


@dataclass
class RedisClient:
    """Petit adaptateur Redis avec sérialisation JSON et préfixe de clés."""

    settings: RedisSettings = field(default_factory=RedisSettings)
    _client: Redis | None = field(default=None, init=False, repr=False)

    @property
    def url(self) -> str:
        return self.settings.url

    @property
    def key_prefix(self) -> str:
        return self.settings.key_prefix

    def prefixed_key(self, key: str) -> str:
        if not key:
            raise ValueError("La clé Redis ne peut pas être vide.")
        return f"{self.key_prefix}{key}"

    async def connect(self) -> None:
        """Ouvre et vérifie la connexion; ne marque jamais une fausse santé."""
        if self._client is not None:
            try:
                if await self._client.ping():
                    return
            except (RedisError, OSError):
                pass
            await self.disconnect()

        client = from_url(self.url, decode_responses=True)
        try:
            await client.ping()
        except Exception:
            await client.aclose()
            raise
        self._client = client

    async def disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    async def get(self, key: str) -> Any | None:
        value = await self._get_client().get(self.prefixed_key(key))
        if value is None:
            return None
        try:
            return json.loads(value)
        except (TypeError, json.JSONDecodeError):
            # Tolère les valeurs texte écrites par les versions précédentes.
            return value

    async def set(self, key: str, value: Any, ttl_seconds: int | None = None) -> None:
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise ValueError("ttl_seconds doit être supérieur à zéro.")
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        await self._get_client().set(
            self.prefixed_key(key), payload, ex=ttl_seconds
        )

    async def delete(self, key: str) -> None:
        await self._get_client().delete(self.prefixed_key(key))

    async def health_check(self) -> bool:
        client = self._client
        if client is None:
            return False
        try:
            return bool(await client.ping())
        except (RedisError, OSError):
            return False

    def _get_client(self) -> Redis:
        if self._client is None:
            raise RuntimeError("Redis n'est pas connecté; appeler connect() d'abord.")
        return self._client


redis_client = RedisClient()
