import asyncio

import pytest

from workflows.engine import StepStatus, WorkflowEngine


@pytest.mark.asyncio
async def test_workflow_retries_transient_failure_and_is_idempotent(tmp_path):
    attempts = {"count": 0}

    def handler(agent, action, context):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("transient")
        return {"ok": True, "agent": agent, "action": action}

    engine = WorkflowEngine(workflows_dir=tmp_path, agent_handler=handler, max_retries=2)
    (tmp_path / "simple.yaml").write_text("id: simple\nname: Simple\nversion: '1'\npriority: P3\ndomain: test\nsteps:\n  - id: one\n    agent: test-agent\n    action: run\n", encoding="utf-8")
    engine.SUPPORTED = ("simple",)
    engine.reload()
    first = await engine.execute("simple", {"mission_id": "m1"}, idempotency_key="same")
    second = await engine.execute("simple", {"mission_id": "m1"}, idempotency_key="same")
    assert first.status == "COMPLETED"
    assert first.step_results["one"].status == StepStatus.SUCCESS
    assert first.attempts["one"] == 2
    assert second.execution_id == first.execution_id
    assert attempts["count"] == 2


@pytest.mark.asyncio
async def test_workflow_cancellation_stops_remaining_steps(tmp_path):
    gate = asyncio.Event()

    def handler(agent, action, context):
        return {"ok": True}

    engine = WorkflowEngine(workflows_dir=tmp_path, agent_handler=handler)
    (tmp_path / "cancel.yaml").write_text("id: cancel\nname: Cancel\nversion: '1'\npriority: P3\ndomain: test\nsteps:\n  - id: one\n    agent: test-agent\n    action: run\n", encoding="utf-8")
    engine.SUPPORTED = ("cancel",)
    engine.reload()
    gate.set()
    result = await engine.execute("cancel", {"mission_id": "m1"}, cancellation_event=gate)
    assert result.status == "CANCELLED"
