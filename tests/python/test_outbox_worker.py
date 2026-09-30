import pytest

from core.events.bus import create_event_envelope
from core.events.outbox_worker import InMemoryOutboxStore, OutboxWorker


@pytest.mark.asyncio
async def test_outbox_worker_retries_then_publishes() -> None:
    store = InMemoryOutboxStore()
    await store.append(create_event_envelope("TASK_CREATED", "test", "corr-1"))
    attempts = 0

    async def dispatch(_event):
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("temporary")

    worker = OutboxWorker(store, dispatch, max_attempts=3, base_backoff_seconds=0)
    assert (await worker.run_once())["retried"] == 1
    assert (await worker.run_once())["retried"] == 1
    assert (await worker.run_once())["succeeded"] == 1
    assert next(iter(store.items.values())).status == "PUBLISHED"


@pytest.mark.asyncio
async def test_outbox_worker_moves_permanent_failure_to_dead_letter() -> None:
    store = InMemoryOutboxStore()
    await store.append(create_event_envelope("TASK_FAILED", "test", "corr-2"))

    async def dispatch(_event):
        raise RuntimeError("permanent")

    worker = OutboxWorker(store, dispatch, max_attempts=2, base_backoff_seconds=0)
    await worker.run_once()
    result = await worker.run_once()
    assert result["dead_lettered"] == 1
    item = next(iter(store.items.values()))
    assert item.status == "DEAD_LETTER"
    assert item.attempts == 2
