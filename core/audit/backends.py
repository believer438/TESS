"""Backends de persistance pour l'audit."""

from __future__ import annotations

from abc import ABC, abstractmethod

from core.audit.models import AuditLogEntry
from core.database.connection import DatabaseManager, db_manager
from core.database.models.audit import AuditLog


class AuditBackend(ABC):
    @abstractmethod
    async def write(self, entry: AuditLogEntry) -> None:
        ...

    @abstractmethod
    async def flush(self) -> None:
        ...


class InMemoryAuditBackend(AuditBackend):
    """Backend en mémoire pour tests et développement sans PostgreSQL."""

    def __init__(self) -> None:
        self.entries: list[AuditLogEntry] = []

    async def write(self, entry: AuditLogEntry) -> None:
        self.entries.append(entry)

    async def flush(self) -> None:
        return None


def _entry_to_orm(entry: AuditLogEntry) -> AuditLog:
    """Mappe une entrée d'audit vers le modèle ORM canonique audit.audit_logs."""
    record = entry.to_record()
    return AuditLog(
        audit_id=record["audit_id"],
        who=record["who"],
        what=record["what"],
        occurred_at=record["when"],
        where_location=record["where"],
        why_reason=record["why"],
        which_agent=record["which_agent"],
        which_tool=record["which_tool"],
        result_status=record["result"],
        request_id=record["request_id"] or "",
        correlation_id=record["correlation_id"] or "",
        mission_id=record["mission_id"],
        policy_id=record["policy_id"],
        authorization_id=record["authorization_id"],
        metadata_json=record["metadata"],
    )


class PostgresAuditBackend(AuditBackend):
    """Backend PostgreSQL via SQLAlchemy ORM et db_manager."""

    def __init__(self, manager: DatabaseManager | None = None) -> None:
        self._db = manager or db_manager
        self._buffer: list[AuditLogEntry] = []

    async def write(self, entry: AuditLogEntry) -> None:
        self._buffer.append(entry)

    async def flush(self) -> None:
        if not self._buffer:
            return
        async with self._db.session() as session:
            for entry in self._buffer:
                session.add(_entry_to_orm(entry))
        self._buffer.clear()


def resolve_audit_backend() -> AuditBackend:
    """PostgreSQL si db_manager connecté, sinon mémoire (Phase 0)."""
    if db_manager.is_connected:
        return PostgresAuditBackend(db_manager)
    return InMemoryAuditBackend()
