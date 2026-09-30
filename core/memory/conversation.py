"""Mémoire de conversation (session) — historique et entités résolues."""

from __future__ import annotations

from typing import Any

from core.memory.base import InMemoryDomainStore, MemoryDomain
from core.types.context_models import ConversationTurn


class ConversationMemory(InMemoryDomainStore):
    """Mémoire éphémère de session — ne mélange jamais user/bank/city."""

    def __init__(self) -> None:
        super().__init__(MemoryDomain.CONVERSATION)

    def append_turn(self, session_id: str, turn: ConversationTurn) -> None:
        turns: list[dict[str, Any]] = self.get(session_id, "turns") or []
        turns.append(
            {
                "role": turn.role,
                "content": turn.content,
                "timestamp": turn.timestamp.isoformat(),
                "entities": turn.entities,
            }
        )
        self.set(session_id, "turns", turns)

    def get_turns(self, session_id: str) -> list[dict[str, Any]]:
        return self.get(session_id, "turns") or []

    def set_entity(self, session_id: str, name: str, value: Any) -> None:
        entities: dict[str, Any] = self.get(session_id, "entities") or {}
        entities[name] = value
        self.set(session_id, "entities", entities)

    def get_entity(self, session_id: str, name: str) -> Any | None:
        entities: dict[str, Any] = self.get(session_id, "entities") or {}
        return entities.get(name)

    def get_last_assistant_entity(self, session_id: str, entity_type: str) -> Any | None:
        """Retourne la dernière entité du type demandé (ex: person, place)."""
        entities: dict[str, Any] = self.get(session_id, "entities") or {}
        last = entities.get(f"last_{entity_type}")
        if last is not None:
            return last
        for turn in reversed(self.get_turns(session_id)):
            found = turn.get("entities", {}).get(entity_type)
            if found is not None:
                return found
        return None
