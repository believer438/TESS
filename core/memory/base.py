"""Base abstraite pour les stores mémoire TESS — isolation stricte par scope."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class MemoryDomain(str, Enum):
    """Domaines mémoire strictement séparés — USER ≠ BANK ≠ UNIVERSITY ≠ CITY."""

    CONVERSATION = "conversation"
    USER = "user"
    MISSION = "mission"
    INSTITUTIONAL_BANK = "institutional_bank"
    INSTITUTIONAL_UNIVERSITY = "institutional_university"
    INSTITUTIONAL_CITY = "institutional_city"
    GEO = "geo"


@dataclass
class MemoryEntry:
    key: str
    value: Any
    domain: MemoryDomain
    scope_id: str
    created_at: datetime = field(default_factory=datetime.utcnow)
    expires_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class MemoryStoreBase(ABC):
    """Interface commune — chaque implémentation ne gère qu'un seul domaine."""

    domain: MemoryDomain

    @abstractmethod
    def set(self, scope_id: str, key: str, value: Any, *, expires_at: datetime | None = None) -> MemoryEntry:
        ...

    @abstractmethod
    def get(self, scope_id: str, key: str) -> Any | None:
        ...

    @abstractmethod
    def list_keys(self, scope_id: str) -> list[str]:
        ...

    @abstractmethod
    def delete(self, scope_id: str, key: str) -> bool:
        ...

    def _storage_key(self, scope_id: str, key: str) -> str:
        return f"{self.domain.value}:{scope_id}:{key}"


class InMemoryDomainStore(MemoryStoreBase):
    """Store en mémoire pour un domaine unique."""

    def __init__(self, domain: MemoryDomain) -> None:
        self.domain = domain
        self._store: dict[str, MemoryEntry] = {}

    def set(
        self,
        scope_id: str,
        key: str,
        value: Any,
        *,
        expires_at: datetime | None = None,
    ) -> MemoryEntry:
        entry = MemoryEntry(
            key=key,
            value=value,
            domain=self.domain,
            scope_id=scope_id,
            expires_at=expires_at,
        )
        self._store[self._storage_key(scope_id, key)] = entry
        return entry

    def get(self, scope_id: str, key: str) -> Any | None:
        storage_key = self._storage_key(scope_id, key)
        entry = self._store.get(storage_key)
        if entry is None:
            return None
        if entry.expires_at and entry.expires_at < datetime.utcnow():
            del self._store[storage_key]
            return None
        return entry.value

    def list_keys(self, scope_id: str) -> list[str]:
        prefix = f"{self.domain.value}:{scope_id}:"
        return [
            k.split(":", 2)[2]
            for k in self._store
            if k.startswith(prefix)
        ]

    def delete(self, scope_id: str, key: str) -> bool:
        return self._store.pop(self._storage_key(scope_id, key), None) is not None
