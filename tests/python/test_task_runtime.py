import asyncio
import pytest

from core.tasks.runtime import IdempotencyConflictError, TaskRuntime, TaskState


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


async def test_non_idempotent_task_is_not_retried_after_uncertain_failure():
    runtime = TaskRuntime()
    calls = 0

    async def external_action():
        nonlocal calls
        calls += 1
        raise RuntimeError("provider response lost after submission")

    first = await runtime.run(
        "call-1",
        "external-action-1",
        external_action,
        max_attempts=4,
        retry_safe=False,
        input_hash="a" * 64,
    )
    replay = await runtime.run(
        "call-1-retry",
        "external-action-1",
        external_action,
        retry_safe=True,
        input_hash="a" * 64,
    )

    assert first.state == TaskState.FAILED
    assert replay is first
    assert calls == 1


async def test_non_idempotent_deterministic_error_is_not_replayed():
    runtime = TaskRuntime()
    calls = 0

    async def invalid_external_action():
        nonlocal calls
        calls += 1
        raise ValueError("provider rejected request")

    with pytest.raises(ValueError, match="provider rejected"):
        await runtime.run(
            "call-invalid",
            "external-action-invalid",
            invalid_external_action,
            retry_safe=False,
            input_hash="c" * 64,
        )

    replay = await runtime.run(
        "call-invalid-retry",
        "external-action-invalid",
        invalid_external_action,
        retry_safe=True,
        input_hash="c" * 64,
    )
    assert replay.state == TaskState.FAILED
    assert calls == 1


async def test_idempotency_key_cannot_be_reused_for_different_tool_input():
    runtime = TaskRuntime()

    async def result():
        return {"status": "SUCCESS"}

    await runtime.run(
        "tool-1",
        "user-tool-key-1",
        result,
        input_hash="a" * 64,
    )
    with pytest.raises(IdempotencyConflictError, match="autre entrée"):
        await runtime.run(
            "tool-1-retry",
            "user-tool-key-1",
            result,
            input_hash="b" * 64,
        )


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
