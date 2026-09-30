"""Memory Agent — mémoire session/mission in-memory."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus

MemoryScope = Literal["session", "mission", "user"]


@dataclass
class MemoryEntry:
    key: str
    value: Any
    scope: MemoryScope
    scope_id: str
    stored_at: str


@dataclass
class MemoryAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)
    _store: dict[str, MemoryEntry] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="memory-agent",
            name="Memory Agent",
            domain="core",
            description="Mémoire session et mission — stockage et rappel.",
            permissions=["core:memory"],
            tools=["store_memory", "recall_memory", "list_memories"],
            scope=["core", "memory"],
            can=[
                "stocker des faits par session/mission",
                "rappeler des entrées par clé",
                "lister les mémoires d'un scope",
            ],
            cannot=[
                "accéder à PostgreSQL ou Redis directement",
                "effacer l'audit trail",
                "stocker des secrets en clair",
            ],
            keywords=["mémoire", "memory", "rappel", "historique"],
            risk_level="LOW",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = str(input.context.get("memory_action", "store"))
        key = str(input.context.get("memory_key", "last_intent"))
        scope = str(input.context.get("memory_scope", "session"))
        scope_id = str(input.context.get("session_id", input.mission_id))

        if action == "recall":
            entry = self._get(key, scope, scope_id)  # type: ignore[arg-type]
            output = {"found": entry is not None, "entry": self._serialize(entry) if entry else None}
            message = "Mémoire rappelée." if entry else "Aucune entrée trouvée."
        elif action == "list":
            entries = self._list(scope, scope_id)  # type: ignore[arg-type]
            output = {"entries": [self._serialize(e) for e in entries]}
            message = f"{len(entries)} entrée(s) en mémoire."
        else:
            value = input.context.get("memory_value", input.intent)
            entry = self._store_entry(key, value, scope, scope_id)  # type: ignore[arg-type]
            output = {"stored": self._serialize(entry)}
            message = "Entrée mémorisée."

        await self.emit(
            "agent.memory.updated",
            input.correlation_id,
            {"action": action, "key": key, "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output=output,
        )

    def _store_key(self, key: str, scope: MemoryScope, scope_id: str) -> str:
        return f"{scope}:{scope_id}:{key}"

    def _store_entry(
        self, key: str, value: Any, scope: MemoryScope, scope_id: str
    ) -> MemoryEntry:
        entry = MemoryEntry(
            key=key,
            value=value,
            scope=scope,
            scope_id=scope_id,
            stored_at=datetime.now(timezone.utc).isoformat(),
        )
        self._store[self._store_key(key, scope, scope_id)] = entry
        return entry

    def _get(self, key: str, scope: MemoryScope, scope_id: str) -> MemoryEntry | None:
        return self._store.get(self._store_key(key, scope, scope_id))

    def _list(self, scope: MemoryScope, scope_id: str) -> list[MemoryEntry]:
        prefix = f"{scope}:{scope_id}:"
        return [e for k, e in self._store.items() if k.startswith(prefix)]

    def _serialize(self, entry: MemoryEntry) -> dict[str, Any]:
        return {
            "key": entry.key,
            "value": entry.value,
            "scope": entry.scope,
            "scope_id": entry.scope_id,
            "stored_at": entry.stored_at,
        }
