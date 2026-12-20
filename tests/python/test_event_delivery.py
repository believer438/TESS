"""Livraison des événements et reprise des abonnés."""

import asyncio

import pytest

from core.events.bus import AsyncEventBus, EventDeliveryError, create_event_envelope
from core.events.outbox_worker import InMemoryOutboxStore, OutboxWorker


@pytest.mark.asyncio
async def test_strict_delivery_retries_failed_subscribers() -> None:
    bus = AsyncEventBus(max_history=2)
    store = InMemoryOutboxStore()
    event = create_event_envelope("TASK_CREATED", "test", "corr")
    attempts = 0

    async def subscriber(_event):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("temporary")

    bus.subscribe("TASK_CREATED", subscriber)
    await store.append(event)

    async def dispatch(envelope):
        await bus.publish(envelope, persist=False, strict=True)

    worker = OutboxWorker(store, dispatch, base_backoff_seconds=0)
    assert (await worker.run_once())["retried"] == 1
    assert (await worker.run_once())["succeeded"] == 1
    assert attempts == 2
    assert [item.event_id for item in bus.get_history()] == [event.event_id]


@pytest.mark.asyncio
async def test_default_delivery_isolates_errors_and_strict_awaits_all() -> None:
    bus = AsyncEventBus()
    event = create_event_envelope("TASK_CREATED", "test", "corr")
    completed = []

    def future_handler(_event):
        future = asyncio.get_running_loop().create_future()
        asyncio.get_running_loop().call_soon(future.set_result, None)
        return future

    async def failing(_event):
        raise RuntimeError("failure")

    async def successful(_event):
        completed.append(True)

    bus.subscribe("TASK_CREATED", future_handler)
    bus.subscribe("TASK_CREATED", failing)
    bus.subscribe("TASK_CREATED", successful)
    await bus.publish(event)
    with pytest.raises(EventDeliveryError):
        await bus.publish(event, persist=False, strict=True)
    assert len(completed) == 2
    assert len(bus.get_history()) == 1


@pytest.mark.asyncio
async def test_history_deduplication_respects_eviction_and_clear() -> None:
    bus = AsyncEventBus(max_history=1)
    first = create_event_envelope("A", "test", "corr")
    second = create_event_envelope("B", "test", "corr")
    await bus.publish(first)
    await bus.publish(second)
    await bus.publish(first)
    assert bus.get_history() == [first]
    bus.clear_history()
    await bus.publish(first)
    assert bus.get_history() == [first]
