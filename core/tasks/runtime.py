from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import StrEnum
from time import monotonic
from typing import Awaitable, Callable, Any


class TaskState(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


@dataclass
class TaskRecord:
    task_id: str
    idempotency_key: str
    state: TaskState = TaskState.PENDING
    attempts: int = 0
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: float = field(default_factory=monotonic)
    updated_at: float = field(default_factory=monotonic)


class TaskRuntime:
    """Runtime local déterministe; l'adapter Redis/queue peut reprendre le même contrat."""

    def __init__(self) -> None:
        self._records: dict[str, TaskRecord] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._workers: dict[str, asyncio.Task[TaskRecord]] = {}

    async def run(
        self,
        task_id: str,
        idempotency_key: str,
        handler: Callable[[], Awaitable[dict[str, Any]]],
        *,
        max_attempts: int = 3,
    ) -> TaskRecord:
        """Exécute une tâche dans l'appel courant avec retry borné.

        Ce chemin conserve le contrat historique utilisé par les tools. Les
        consommateurs qui doivent répondre immédiatement peuvent utiliser
        ``submit`` puis suivre ``get``/``list``.
        """
        lock = self._locks.setdefault(idempotency_key, asyncio.Lock())
        async with lock:
            existing = self._records.get(idempotency_key)
            if existing and existing.state in {
                TaskState.COMPLETED,
                TaskState.CANCELLED,
            }:
                return existing
            if existing and existing.state == TaskState.PAUSED:
                return existing
            record = existing or TaskRecord(task_id=task_id, idempotency_key=idempotency_key)
            self._records[idempotency_key] = record
            return await self._execute_locked(record, handler, max_attempts)

    async def submit(
        self,
        task_id: str,
        idempotency_key: str,
        handler: Callable[[], Awaitable[dict[str, Any]]],
        *,
        max_attempts: int = 3,
    ) -> TaskRecord:
        """Place une tâche dans le worker local et retourne son état initial.

        L'idempotency key est la clé d'unicité du contrat : un second submit
        renvoie l'enregistrement existant et ne lance pas un doublon.
        """
        lock = self._locks.setdefault(idempotency_key, asyncio.Lock())
        async with lock:
            existing = self._records.get(idempotency_key)
            if existing is not None:
                return existing
            record = TaskRecord(task_id=task_id, idempotency_key=idempotency_key)
            self._records[idempotency_key] = record
            self._workers[idempotency_key] = asyncio.create_task(
                self._run_submitted(idempotency_key, handler, max_attempts),
                name=f"tess-task-{task_id}",
            )
            return record

    async def _run_submitted(
        self,
        idempotency_key: str,
        handler: Callable[[], Awaitable[dict[str, Any]]],
        max_attempts: int,
    ) -> TaskRecord:
        lock = self._locks[idempotency_key]
        try:
            async with lock:
                record = self._records[idempotency_key]
                if record.state in {TaskState.PAUSED, TaskState.CANCELLED}:
                    return record
                return await self._execute_locked(record, handler, max_attempts)
        finally:
            self._workers.pop(idempotency_key, None)

    async def _execute_locked(
        self,
        record: TaskRecord,
        handler: Callable[[], Awaitable[dict[str, Any]]],
        max_attempts: int,
    ) -> TaskRecord:
        if max_attempts < 1:
            raise ValueError("max_attempts doit être supérieur ou égal à 1")
        for _ in range(max_attempts):
            record.attempts += 1
            record.state = TaskState.RUNNING
            record.updated_at = monotonic()
            try:
                record.result = await handler()
                record.state = TaskState.COMPLETED
                record.error = None
                record.updated_at = monotonic()
                return record
            except (KeyError, PermissionError, ValueError):
                # Erreurs déterministes de contrat/autorisation ne sont
                # pas transitoires et ne doivent jamais être rejouées.
                raise
            except Exception as exc:  # noqa: BLE001 - frontière worker
                record.error = str(exc)[:500]
                record.updated_at = monotonic()
        record.state = TaskState.FAILED
        record.updated_at = monotonic()
        return record

    async def get(self, idempotency_key: str) -> TaskRecord | None:
        """Retourne l'état courant d'une tâche sans déclencher son exécution."""
        return self._records.get(idempotency_key)

    async def list(self) -> list[TaskRecord]:
        """Retourne un snapshot stable des tâches connues du runtime."""
        return list(self._records.values())

    async def pause(self, idempotency_key: str) -> TaskRecord | None:
        """Met en pause une tâche avant son exécution.

        Une tâche déjà RUNNING n'est pas interrompue brutalement : le worker
        doit atteindre une frontière coopérative explicite avant suspension.
        """
        lock = self._locks.get(idempotency_key)
        if lock is None:
            return None
        async with lock:
            record = self._records.get(idempotency_key)
            if record is None or record.state != TaskState.PENDING:
                return record
            record.state = TaskState.PAUSED
            record.updated_at = monotonic()
            return record

    async def resume(
        self,
        idempotency_key: str,
        handler: Callable[[], Awaitable[dict[str, Any]]],
        *,
        max_attempts: int = 3,
    ) -> TaskRecord | None:
        """Reprend une tâche PAUSED avec le même idempotency key."""
        lock = self._locks.get(idempotency_key)
        if lock is None:
            return None
        async with lock:
            record = self._records.get(idempotency_key)
            if record is None or record.state != TaskState.PAUSED:
                return record
            record.state = TaskState.PENDING
            record.updated_at = monotonic()
            self._workers[idempotency_key] = asyncio.create_task(
                self._run_submitted(idempotency_key, handler, max_attempts),
                name=f"tess-task-resume-{record.task_id}",
            )
            return record

    async def cancel(self, idempotency_key: str) -> TaskRecord | None:
        """Annule une tâche qui n'a pas encore commencé.

        L'annulation forcée d'un handler RUNNING est volontairement refusée
        pour éviter de laisser une intégration externe dans un état inconnu.
        """
        lock = self._locks.get(idempotency_key)
        if lock is None:
            return None
        async with lock:
            record = self._records.get(idempotency_key)
            if record is None or record.state not in {TaskState.PENDING, TaskState.PAUSED}:
                return record
            record.state = TaskState.CANCELLED
            record.updated_at = monotonic()
            return record
