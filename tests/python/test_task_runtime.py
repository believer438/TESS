import asyncio
import pytest

from core.tasks.runtime import TaskRuntime, TaskState


async def test_submit_is_idempotent_and_completes():
    runtime = TaskRuntime()
    calls = 0

    async def handler():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0)
        return {"ok": True}

    first = await runtime.submit("task-1", "idem-1", handler)
    second = await runtime.submit("task-1", "idem-1", handler)
    assert first is second
    assert first.state in {TaskState.PENDING, TaskState.RUNNING, TaskState.COMPLETED}

    while (current := await runtime.get("idem-1")).state not in {TaskState.COMPLETED, TaskState.FAILED}:
        await asyncio.sleep(0)
    assert current.result == {"ok": True}
    assert calls == 1


async def test_task_can_be_paused_resumed_and_cancelled_before_execution():
    runtime = TaskRuntime()

    async def handler():
        return {"ok": True}

    await runtime.submit("task-2", "idem-2", handler)
    paused = await runtime.pause("idem-2")
    assert paused is not None and paused.state == TaskState.PAUSED
    resumed = await runtime.resume("idem-2", handler)
    assert resumed is not None
    while (current := await runtime.get("idem-2")).state not in {TaskState.COMPLETED, TaskState.FAILED}:
        await asyncio.sleep(0)
    assert current.state == TaskState.COMPLETED

    await runtime.submit("task-3", "idem-3", handler)
    cancelled = await runtime.cancel("idem-3")
    assert cancelled is not None and cancelled.state == TaskState.CANCELLED


@pytest.mark.asyncio
async def test_submitted_tasks_have_bounded_priority_queue_and_concurrency():
    runtime = TaskRuntime(max_concurrency=1, max_queue_size=2)
    started = asyncio.Event()
    release = asyncio.Event()
    order: list[str] = []

    async def blocking():
        order.append("blocking")
        started.set()
        await release.wait()
        return {"ok": True}

    async def low():
        order.append("low")
        return {"ok": True}

    async def critical():
        order.append("critical")
        return {"ok": True}

    await runtime.submit("task-blocking", "idem-blocking", blocking, priority="normal")
    await started.wait()
    await runtime.submit("task-low", "idem-low", low, priority="low")
    await runtime.submit("task-critical", "idem-critical", critical, priority="critical")
    with pytest.raises(RuntimeError, match="TASK_QUEUE_FULL"):
        await runtime.submit("task-overflow", "idem-overflow", low, priority="low")

    release.set()
    while (current := await runtime.get("idem-critical")).state not in {TaskState.COMPLETED, TaskState.FAILED}:
        await asyncio.sleep(0)
    while (current := await runtime.get("idem-low")).state not in {TaskState.COMPLETED, TaskState.FAILED}:
        await asyncio.sleep(0)
    assert order == ["blocking", "critical", "low"]
    assert (await runtime.capacity())["queued"] == 0
