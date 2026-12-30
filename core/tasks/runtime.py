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


class IdempotencyConflictError(ValueError):
    """An idempotency key was reused for a different operation payload."""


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
    priority: str = "normal"
    queue_time_ms: int = 0
    retry_safe: bool = True
    input_hash: str | None = None


class TaskRuntime:
    """Runtime local déterministe; l'adapter Redis/queue peut reprendre le même contrat."""

    def __init__(self, *, max_concurrency: int = 4, max_queue_size: int = 64) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency doit être supérieur ou égal à 1")
        if max_queue_size < 1:
            raise ValueError("max_queue_size doit être supérieur ou égal à 1")
        self._records: dict[str, TaskRecord] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._workers: dict[str, asyncio.Task[TaskRecord]] = {}
        self._queue: asyncio.PriorityQueue[tuple[int, int, str, Callable[[], Awaitable[dict[str, Any]]], int]] = asyncio.PriorityQueue(maxsize=max_queue_size)
        self._queue_size = max_queue_size
        self._pending_submitted = 0
        self._sequence = 0
        self._queue_lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._dispatcher: asyncio.Task[None] | None = None
        self.max_concurrency = max_concurrency

    @staticmethod
    def _priority_value(priority: str) -> int:
        values = {"critical": 0, "high": 1, "normal": 2, "low": 3, "p0": 0, "p1": 1, "p2": 2, "p3": 2, "p4": 3}
        return values.get(str(priority).casefold(), 2)

    def _ensure_dispatcher(self) -> None:
        if self._dispatcher is None or self._dispatcher.done():
            self._dispatcher = asyncio.create_task(self._dispatch_loop(), name="tess-task-dispatcher")

    async def _dispatch_loop(self) -> None:
        while True:
            priority, sequence, idempotency_key, handler, max_attempts = await self._queue.get()
            del priority, sequence
            async with self._queue_lock:
                self._pending_submitted = max(0, self._pending_submitted - 1)
            record = self._records.get(idempotency_key)
            if record is None or record.state in {TaskState.PAUSED, TaskState.CANCELLED}:
                self._queue.task_done()
                continue
            await self._semaphore.acquire()
            worker = asyncio.create_task(
                self._run_submitted(idempotency_key, handler, max_attempts, permit_acquired=True),
                name=f"tess-task-{record.task_id}",
            )
            self._workers[idempotency_key] = worker
            self._queue.task_done()

    async def capacity(self) -> dict[str, int]:
        async with self._queue_lock:
            return {
                "max_concurrency": self.max_concurrency,
                "active": len(self._workers),
                "queued": self._pending_submitted,
                "max_queue_size": self._queue_size,
            }

    async def run(
        self,
        task_id: str,
        idempotency_key: str,
        handler: Callable[[], Awaitable[dict[str, Any]]],
        *,
        max_attempts: int = 3,
        retry_safe: bool = True,
        input_hash: str | None = None,
    ) -> TaskRecord:
        """Exécute une tâche dans l'appel courant avec retry borné.

        Ce chemin conserve le contrat historique utilisé par les tools. Les
        consommateurs qui doivent répondre immédiatement peuvent utiliser
        ``submit`` puis suivre ``get``/``list``.
        """
        lock = self._locks.setdefault(idempotency_key, asyncio.Lock())
        async with lock:
            existing = self._records.get(idempotency_key)
            if existing and existing.input_hash and input_hash and existing.input_hash != input_hash:
                raise IdempotencyConflictError(
                    "La clé d'idempotence est déjà liée à une autre entrée"
                )
            if existing and existing.state in {
                TaskState.COMPLETED,
                TaskState.CANCELLED,
            }:
                return existing
            if existing and existing.state == TaskState.FAILED and not existing.retry_safe:
                return existing
            if existing and existing.state == TaskState.PAUSED:
                return existing
            record = existing or TaskRecord(
                task_id=task_id,
                idempotency_key=idempotency_key,
                retry_safe=retry_safe,
                input_hash=input_hash,
            )
            # A later request may tighten retry behavior, never relax a key
            # that was originally declared unsafe to replay.
            record.retry_safe = record.retry_safe and retry_safe
            if record.input_hash is None:
                record.input_hash = input_hash
            self._records[idempotency_key] = record
            return await self._execute_locked(
                record,
                handler,
                max_attempts if record.retry_safe else 1,
            )

    async def submit(
        self,
        task_id: str,
        idempotency_key: str,
        handler: Callable[[], Awaitable[dict[str, Any]]],
        *,
        max_attempts: int = 3,
        priority: str = "normal",
        retry_safe: bool = True,
        input_hash: str | None = None,
    ) -> TaskRecord:
        """Place une tâche dans le worker local et retourne son état initial.

        L'idempotency key est la clé d'unicité du contrat : un second submit
        renvoie l'enregistrement existant et ne lance pas un doublon.
        """
        lock = self._locks.setdefault(idempotency_key, asyncio.Lock())
        async with lock:
            existing = self._records.get(idempotency_key)
            if existing is not None:
                if existing.input_hash and input_hash and existing.input_hash != input_hash:
                    raise IdempotencyConflictError(
                        "La clé d'idempotence est déjà liée à une autre entrée"
                    )
                return existing
            async with self._queue_lock:
                if self._pending_submitted >= self._queue_size:
                    raise RuntimeError("TASK_QUEUE_FULL")
                self._sequence += 1
                self._pending_submitted += 1
                sequence = self._sequence
            record = TaskRecord(
                task_id=task_id,
                idempotency_key=idempotency_key,
                priority=priority,
                retry_safe=retry_safe,
                input_hash=input_hash,
            )
            self._records[idempotency_key] = record
            try:
                self._queue.put_nowait((
                    self._priority_value(priority),
                    sequence,
                    idempotency_key,
                    handler,
                    max_attempts if retry_safe else 1,
                ))
            except asyncio.QueueFull as exc:
                async with self._queue_lock:
                    self._pending_submitted = max(0, self._pending_submitted - 1)
                self._records.pop(idempotency_key, None)
                raise RuntimeError("TASK_QUEUE_FULL") from exc
            self._ensure_dispatcher()
            return record

    async def _run_submitted(
        self,
        idempotency_key: str,
        handler: Callable[[], Awaitable[dict[str, Any]]],
        max_attempts: int,
        *,
        permit_acquired: bool = False,
    ) -> TaskRecord:
        lock = self._locks[idempotency_key]
        if not permit_acquired:
            await self._semaphore.acquire()
        try:
            async with lock:
                record = self._records[idempotency_key]
                if record.state in {TaskState.PAUSED, TaskState.CANCELLED}:
                    return record
                return await self._execute_locked(record, handler, max_attempts)
        finally:
            self._semaphore.release()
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
            record.queue_time_ms = max(0, int((record.updated_at - record.created_at) * 1000))
            try:
                record.result = await handler()
                record.state = TaskState.COMPLETED
                record.error = None
                record.updated_at = monotonic()
                return record
            except (KeyError, PermissionError, ValueError) as exc:
                # Erreurs déterministes de contrat/autorisation ne sont
                # pas transitoires et ne doivent jamais être rejouées.
                record.error = str(exc)[:500]
                record.state = TaskState.FAILED
                record.updated_at = monotonic()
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
