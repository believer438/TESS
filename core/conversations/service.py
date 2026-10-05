"""Service de conversations avec fallback local durable.

Le service utilise l'identifiant de session TESS comme identifiant public de
conversation. Cela garde le contrat compatible avec le gateway `/chat` et
évite d'inventer un second identifiant opaque côté frontend.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ConversationMessage(BaseModel):
    id: str
    role: str
    content: str
    created_at: datetime


class ConversationSummary(BaseModel):
    id: str
    title: str
    mode: str = "assistant"
    created_at: datetime
    updated_at: datetime
    matches: list[str] = Field(default_factory=list)


class ConversationService:
    """Historique contrôlé, durable en local et isolé par ``user_id``."""

    def __init__(self, *, path: str | Path | None = None, store: Any | None = None) -> None:
        self.path = Path(path or os.getenv("TESS_CONVERSATIONS_PATH", "data/runtime/conversations.json"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.store = store
        self._records: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(value, dict):
            self._records = value

    async def append_turn(
        self,
        *,
        user_id: str,
        session_id: str,
        role: str,
        content: str,
        mode: str = "assistant",
        title: str | None = None,
    ) -> ConversationSummary:
        if not user_id or not session_id or not content.strip():
            raise ValueError("user_id, session_id et content sont requis")
        if self.store is not None and self._db_user(user_id) is not None:
            return await self.store.append_turn(
                user_id=user_id, session_id=session_id, role=role,
                content=content, mode=mode, title=title,
            )
        now = datetime.now(UTC)
        async with self._lock:
            record = self._records.get(session_id)
            if record is None:
                record = {
                    "user_id": user_id,
                    "title": (title or content).strip()[:128],
                    "mode": mode,
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                    "messages": [],
                }
                self._records[session_id] = record
            elif record.get("user_id") != user_id:
                raise PermissionError("Conversation inaccessible")
            record["updated_at"] = now.isoformat()
            record.setdefault("messages", []).append({
                "id": f"msg_{time.time_ns()}",
                "role": role,
                "content": content,
                "created_at": now.isoformat(),
            })
            await self._persist()
            return self._summary(session_id, record)

    async def list_for_user(self, user_id: str, search: str = "") -> list[ConversationSummary]:
        if self.store is not None and self._db_user(user_id) is not None:
            return await self.store.list_for_user(user_id, search)
        needle = search.strip().lower()
        async with self._lock:
            result = []
            for session_id, record in self._records.items():
                if record.get("user_id") != user_id:
                    continue
                if needle:
                    haystack = " ".join(
                        [str(record.get("title", ""))]
                        + [str(item.get("content", "")) for item in record.get("messages", [])]
                    ).lower()
                    if needle not in haystack:
                        continue
                result.append(self._summary(session_id, record, search=needle))
            return sorted(result, key=lambda item: item.updated_at, reverse=True)

    async def messages_for_user(self, user_id: str, session_id: str) -> list[ConversationMessage] | None:
        if self.store is not None and self._db_user(user_id) is not None:
            return await self.store.messages_for_user(user_id, session_id)
        async with self._lock:
            record = self._records.get(session_id)
            if record is None:
                return None
            if record.get("user_id") != user_id:
                raise PermissionError("Conversation inaccessible")
            return [ConversationMessage.model_validate(item) for item in record.get("messages", [])]

    async def delete(self, user_id: str, session_id: str) -> bool:
        if self.store is not None and self._db_user(user_id) is not None:
            return await self.store.delete(user_id, session_id)
        async with self._lock:
            record = self._records.get(session_id)
            if record is None:
                return False
            if record.get("user_id") != user_id:
                raise PermissionError("Conversation inaccessible")
            del self._records[session_id]
            await self._persist()
            return True

    @staticmethod
    def _summary(session_id: str, record: dict[str, Any], *, search: str = "") -> ConversationSummary:
        matches: list[str] = []
        if search:
            for item in record.get("messages", []):
                content = str(item.get("content", ""))
                if search in content.lower():
                    matches.append(content[:240])
                if len(matches) >= 3:
                    break
        return ConversationSummary(
            id=session_id,
            title=str(record.get("title") or "Nouvelle conversation"),
            mode=str(record.get("mode") or "assistant"),
            created_at=datetime.fromisoformat(str(record["created_at"])),
            updated_at=datetime.fromisoformat(str(record["updated_at"])),
            matches=matches,
        )

    async def _persist(self) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self._records, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.replace(temporary, self.path)

    @staticmethod
    def _db_user(user_id: str) -> UUID | None:
        try:
            return UUID(user_id)
        except (ValueError, AttributeError):
            return None


__all__ = ["ConversationMessage", "ConversationService", "ConversationSummary"]
