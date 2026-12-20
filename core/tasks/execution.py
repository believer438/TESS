"""Limite temporelle des délégations asynchrones."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import TypeVar

T = TypeVar("T")


class TaskOutcomeUnknown(TimeoutError):
    """Le délai a expiré sans résultat confirmé par le délégataire."""


async def execute_with_timeout(operation: Awaitable[T], *, timeout_seconds: float) -> T:
    """Attendre une délégation sans relancer une opération au résultat inconnu."""
    task = asyncio.ensure_future(operation)

    def consume_result(completed: asyncio.Future[T]) -> None:
        if not completed.cancelled():
            completed.exception()

    try:
        done, _ = await asyncio.wait({task}, timeout=timeout_seconds)
        if task in done:
            return task.result()
        task.cancel()
        task.add_done_callback(consume_result)
        raise TaskOutcomeUnknown("Délai dépassé, résultat à vérifier avant toute nouvelle tentative")
    except asyncio.CancelledError:
        task.cancel()
        task.add_done_callback(consume_result)
        raise
    except TaskOutcomeUnknown:
        raise
    except TimeoutError as exc:
        raise TaskOutcomeUnknown("Délai dépassé, résultat à vérifier avant toute nouvelle tentative") from exc
