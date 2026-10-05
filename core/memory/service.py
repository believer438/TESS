"""Service mémoire utilisateur explicite et isolé par utilisateur."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.memory.user import UserMemory


class UserMemoryItem(BaseModel):
    key: str
    value: Any
    updated_at: datetime


class UserMemoryService:
    """Gère seulement les préférences explicitement autorisées par ``UserMemory``.

    Le fichier local est un fallback durable pour le développement lorsque PostgreSQL
    n'est pas disponible. Le namespace utilisateur reste obligatoire et les clés sont
    validées par le store de domaine existant.
    """

    def __init__(
        self,
        *,
        event_bus: AsyncEventBus | None = None,
        path: str | Path = "data/runtime/user-memory.json",
        store: Any | None = None,
    ) -> None:
        self.event_bus = event_bus
        self.store = store
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._memory = UserMemory()
        self._updated: dict[str, dict[str, datetime]] = {}
        self._lock = asyncio.Lock()
        if self.store is None:
            self._load()

    @property
    def allowed_keys(self) -> tuple[str, ...]:
        return tuple(sorted(UserMemory.ALLOWED_KEYS))

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        for user_id, values in raw.items():
            if not isinstance(user_id, str) or not isinstance(values, dict):
                continue
            for key, item in values.items():
                if key not in UserMemory.ALLOWED_KEYS or not isinstance(item, dict) or "value" not in item:
                    continue
                self._memory.set(user_id, key, item["value"])
                try:
                    updated = datetime.fromisoformat(str(item.get("updated_at"))).astimezone(UTC)
                except (TypeError, ValueError):
                    updated = datetime.now(UTC)
                self._updated.setdefault(user_id, {})[key] = updated

    async def list_for_user(self, user_id: str) -> list[UserMemoryItem]:
        async with self._lock:
            if self.store is not None:
                return await self.store.list_for_user(user_id)
            keys = self._memory.list_keys(user_id)
            return [
                UserMemoryItem(
                    key=key,
                    value=self._memory.get(user_id, key),
                    updated_at=self._updated.get(user_id, {}).get(key, datetime.now(UTC)),
                )
                for key in sorted(keys)
            ]

    async def set(self, user_id: str, key: str, value: Any) -> UserMemoryItem:
        if not user_id:
            raise ValueError("user_id requis")
        if key not in UserMemory.ALLOWED_KEYS:
            raise PermissionError(f"Clé '{key}' interdite en mémoire utilisateur")
        updated_at = datetime.now(UTC)
        async with self._lock:
            item = UserMemoryItem(key=key, value=value, updated_at=updated_at)
            if self.store is None:
                self._memory.set_preference(user_id, key, value)
                self._updated.setdefault(user_id, {})[key] = updated_at
                await self._persist()
            else:
                await self.store.save(user_id, item)
        await self._publish(EventType.MEMORY_UPDATED, user_id, item)
        return item

    async def delete(self, user_id: str, key: str) -> bool:
        async with self._lock:
            if self.store is None:
                deleted = self._memory.delete(user_id, key)
                self._updated.get(user_id, {}).pop(key, None)
                if deleted:
                    await self._persist()
            else:
                deleted = await self.store.delete(user_id, key)
        if deleted:
            await self._publish(EventType.MEMORY_DELETED, user_id, {"key": key})
        return deleted

    async def _persist(self) -> None:
        data: dict[str, dict[str, dict[str, Any]]] = {}
        for user_id, values in self._updated.items():
            data[user_id] = {
                key: {
                    "value": self._memory.get(user_id, key),
                    "updated_at": timestamp.isoformat(),
                }
                for key, timestamp in values.items()
                if self._memory.get(user_id, key) is not None
            }
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.replace(temporary, self.path)

    async def _publish(self, event_type: EventType, user_id: str, payload: Any) -> None:
        if self.event_bus is None:
            return
        body = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
        await self.event_bus.publish(create_event_envelope(event_type, "tess-user-memory", user_id, body))


__all__ = ["UserMemoryItem", "UserMemoryService"]
