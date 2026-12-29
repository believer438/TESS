from __future__ import annotations

import json

import pytest

from core.cache import redis as redis_module
from core.cache.redis import RedisClient
from core.database.config import RedisSettings


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expirations: dict[str, int | None] = {}
        self.ping_calls = 0
        self.closed = False
        self.fail_ping = False

    async def ping(self) -> bool:
        self.ping_calls += 1
        if self.fail_ping:
            raise OSError("redis unavailable")
        return True

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def set(self, key: str, value: str, *, ex: int | None = None) -> bool:
        self.values[key] = value
        self.expirations[key] = ex
        return True

    async def delete(self, key: str) -> int:
        return int(self.values.pop(key, None) is not None)

    async def aclose(self) -> None:
        self.closed = True


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> tuple[RedisClient, FakeRedis]:
    fake = FakeRedis()

    def from_url(url: str, *, decode_responses: bool) -> FakeRedis:
        assert url == "redis://cache:6380/2"
        assert decode_responses is True
        return fake

    monkeypatch.setattr(redis_module, "from_url", from_url)
    instance = RedisClient(RedisSettings(host="cache", port=6380, db=2, key_prefix="test:"))
    return instance, fake


@pytest.mark.asyncio
async def test_connect_checks_redis_and_operations_use_json_and_prefix(
    client: tuple[RedisClient, FakeRedis],
) -> None:
    instance, fake = client

    assert await instance.health_check() is False
    await instance.connect()
    assert await instance.health_check() is True
    assert fake.ping_calls == 2

    await instance.set("session:1", {"message": "salut"}, ttl_seconds=30)
    assert fake.values["test:session:1"] == json.dumps(
        {"message": "salut"}, ensure_ascii=False, separators=(",", ":")
    )
    assert fake.expirations["test:session:1"] == 30
    assert await instance.get("session:1") == {"message": "salut"}

    await instance.delete("session:1")
    assert await instance.get("session:1") is None


@pytest.mark.asyncio
async def test_connect_failure_does_not_report_healthy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeRedis()
    fake.fail_ping = True
    monkeypatch.setattr(redis_module, "from_url", lambda *_args, **_kwargs: fake)
    instance = RedisClient(RedisSettings())

    with pytest.raises(OSError, match="redis unavailable"):
        await instance.connect()

    assert await instance.health_check() is False
    assert fake.closed is True


@pytest.mark.asyncio
async def test_methods_require_connection_and_ttl_must_be_positive(
    client: tuple[RedisClient, FakeRedis],
) -> None:
    instance, _ = client
    with pytest.raises(RuntimeError, match="Redis n'est pas connecté"):
        await instance.get("key")

    await instance.connect()
    with pytest.raises(ValueError, match="supérieur à zéro"):
        await instance.set("key", "value", ttl_seconds=0)
    with pytest.raises(ValueError, match="ne peut pas être vide"):
        await instance.delete("")


@pytest.mark.asyncio
async def test_disconnect_closes_client_and_is_idempotent(
    client: tuple[RedisClient, FakeRedis],
) -> None:
    instance, fake = client
    await instance.connect()
    await instance.disconnect()
    await instance.disconnect()

    assert fake.closed is True
    assert await instance.health_check() is False
