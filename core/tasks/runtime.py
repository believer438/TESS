from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import StrEnum
from time import monotonic
from typing import Awaitable, Callable, Any


class TaskState(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass
class TaskRecord:
    task_id: str
    idempotency_key: str
    state: TaskState = TaskState.PENDING
    attempts: int = 0
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: float = field(default_factory=monotonic)


class TaskRuntime:
    """Runtime local déterministe; l'adapter Redis/queue peut reprendre le même contrat."""

    def __init__(self) -> None:
        self._records: dict[str, TaskRecord] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def run(self, task_id: str, idempotency_key: str, handler: Callable[[], Awaitable[dict[str, Any]]], *, max_attempts: int = 3) -> TaskRecord:
        lock = self._locks.setdefault(idempotency_key, asyncio.Lock())
        async with lock:
            existing = self._records.get(idempotency_key)
            if existing and existing.state == TaskState.COMPLETED:
                return existing
            record = existing or TaskRecord(task_id=task_id, idempotency_key=idempotency_key)
            self._records[idempotency_key] = record
            for _ in range(max_attempts):
                record.attempts += 1
                record.state = TaskState.RUNNING
                try:
                    record.result = await handler()
                    record.state = TaskState.COMPLETED
                    record.error = None
                    return record
                except (KeyError, PermissionError, ValueError):
                    # Erreurs déterministes de contrat/autorisation ne sont
                    # pas transitoires et ne doivent jamais être rejouées.
                    raise
                except Exception as exc:  # noqa: BLE001 - frontière worker
                    record.error = str(exc)[:500]
            record.state = TaskState.FAILED
            return record
