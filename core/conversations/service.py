"""Service de conversations avec fallback local durable.

Le service utilise l'identifiant de session TESS comme identifiant public de
conversation. Cela garde le contrat compatible avec le gateway `/chat` et
évite d'inventer un second identifiant opaque côté frontend.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from core.intelligence.preprocessor import is_casual_conversation


def _summary_turns(turns: list[dict[str, str]], query: str) -> list[tuple[int, dict[str, str]]]:
    """Select a small chronological set of older turns relevant to the query."""
    indexed = list(enumerate(turns, start=1))
    if not query.strip():
        return indexed[:4]
    query_terms = set(re.findall(r"[\wÀ-ÿ]{4,}", query.casefold()))
    if not query_terms:
        return indexed[:4]

    def score(item: tuple[int, dict[str, str]]) -> tuple[int, int]:
        index, turn = item
        terms = set(re.findall(r"[\wÀ-ÿ]{4,}", turn["content"].casefold()))
        return len(query_terms & terms), index

    ranked = sorted(indexed, key=score, reverse=True)
    matching = [item for item in ranked if score(item)[0] > 0]
    selected = matching[:4] if matching else indexed[:4]
    return sorted(selected, key=lambda item: item[0])


def _summary_excerpt(content: str, query: str, limit: int) -> str:
    content = " ".join(content.split())
    if len(content) <= limit:
        return content
    terms = sorted(
        set(re.findall(r"[\wÀ-ÿ]{4,}", query)),
        key=lambda term: (-len(term), term.casefold()),
    )
    for term in terms:
        match = re.search(re.escape(term), content, re.IGNORECASE)
        if match:
            start = max(0, min(match.start() - limit // 3, len(content) - limit))
            return content[start:start + limit]
    return content[:limit]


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

    async def context_for_user(
        self,
        user_id: str,
        session_id: str,
        *,
        recent_turns: int = 6,
        summary_chars: int = 1800,
        query: str = "",
    ) -> tuple[list[dict[str, str]], str]:
        """Construit un contexte borné sans perdre l'historique ancien.

        L'endpoint de lecture conserve tous les messages. Le LLM, lui, reçoit
        les derniers tours dans leur forme originale et un condensé factuel
        des tours plus anciens. Cela évite de dépasser les limites de tokens
        tout en permettant à TESS de retrouver un sujet évoqué longtemps
        auparavant.
        """
        messages = await self.messages_for_user(user_id, session_id)
        if not messages:
            return [], ""
        turns = [
            {"role": item.role, "content": item.content}
            for item in messages
            if item.role in {"user", "assistant"} and item.content.strip()
        ]
        recent_turns = max(2, min(recent_turns, 12))
        summary_chars = max(500, min(summary_chars, 4000))
        recent = turns[-recent_turns:]
        older = turns[:-recent_turns]
        if not older:
            return recent, ""

        # Une salutation ou une question sociale ne nécessite pas de charger
        # un résumé historique. Cela garde le chemin léger et évite d'injecter
        # un contexte sans rapport dans une réponse simple.
        normalized_query = " ".join(query.casefold().split())
        if normalized_query in {"bonjour", "salut", "bonsoir", "coucou", "hello", "hi"}:
            return recent, ""
        if query.strip() and is_casual_conversation(query):
            return recent, ""

        # Sélectionner les anciens tours proches de la demande et les restituer
        # dans leur ordre d'origine, avec une limite de caractères partagée.
        selected = _summary_turns(older, query)

        lines: list[str] = []
        used = 0
        excerpt_limit = min(360, max(80, (summary_chars - 80) // max(1, len(selected))))
        for index, turn in selected:
            content = _summary_excerpt(turn["content"], query, excerpt_limit)
            line = f"{index}. {turn['role']}: {content}"
            if used + len(line) + 1 > summary_chars:
                break
            lines.append(line)
            used += len(line) + 1
        requested_history = any(
            marker in normalized_query
            for marker in ("rappelle", "historique", "notre conversation", "ce sujet")
        )
        label = (
            "Historique récupéré à la demande (fenêtre bornée)"
            if requested_history
            else "Historique antérieur (fenêtre bornée)"
        )
        return recent, label + ":\n" + "\n".join(lines)

    async def claim_session(
        self,
        guest_user_id: str,
        user_id: str,
        session_id: str,
    ) -> bool:
        """Transfère une session invitée vers son compte authentifié.

        Le transfert est borné au couple ``guest_user_id/session_id`` et ne
        remplace jamais une conversation existante du compte. Les stores
        PostgreSQL peuvent implémenter ce contrat plus tard ; les sessions
        invitées actuelles sont volontairement stockées dans le fallback local
        car elles n'ont pas d'UUID utilisateur.
        """
        if not guest_user_id or not user_id or not session_id:
            return False
        async with self._lock:
            record = self._records.get(session_id)
            if record is None or record.get("user_id") != guest_user_id:
                return False
            existing = next(
                (
                    value
                    for key, value in self._records.items()
                    if key == session_id and value.get("user_id") == user_id
                ),
                None,
            )
            if existing is not None:
                return False
            record["user_id"] = user_id
            await self._persist()
            return True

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
