"""Transmission des résultats de tâches dans les plans structurés."""

from types import SimpleNamespace

import pytest

from core.intelligence.agents.planning import PlanningLLMAgent
from core.intelligence.types import PlanningStep
from core.mission.models import MissionTask
from core.orchestrator.orchestrator import TessOrchestrator
from core.orchestrator.planning_agent import ExecutionPlan
from core.types.common import ExecutionStatus, MissionPriority


def materialize(steps):
    return TessOrchestrator._materialize_llm_tasks(
        mission_id="m", intent="read", priority=MissionPriority.P3, steps=steps,
        allowed_agents={"reader"}, allowed_capabilities={"read"}, default_agent="reader",
    )


@pytest.mark.parametrize("binding", [
    {"step_id": "missing", "path": []},
    {"step_id": "a", "path": [-1]},
    {"step_id": "a", "path": [True]},
    {"step_id": "a", "path": "id"},
    {"step_id": "a", "path": [], "extra": 1},
])
def test_invalid_binding_rejected(binding):
    assert materialize([
        PlanningStep(step_id="a", action="read"),
        PlanningStep(step_id="b", action="read", dependencies=["a"], argument_bindings={"id": binding}),
    ]) is None


def test_literal_and_binding_cannot_share_a_name():
    assert materialize([
        PlanningStep(step_id="a", action="read"),
        PlanningStep(step_id="b", action="read", dependencies=["a"], arguments={"id": 1},
                     argument_bindings={"id": {"step_id": "a", "path": []}}),
    ]) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("path,expected_calls", [(["items", 0, "id"], 2), (["missing"], 1)])
async def test_result_is_bound_before_next_task(path, expected_calls):
    tasks = materialize([
        PlanningStep(step_id="a", action="read"),
        PlanningStep(step_id="b", action="read", dependencies=["a"], arguments={"limit": 2},
                     argument_bindings={"id": {"step_id": "a", "path": path}}),
    ])
    assert tasks is not None
    calls = []
    updates = []

    async def update_task(*args, **kwargs):
        updates.append((args[1], kwargs["status"]))

    async def update_status(*args):
        pass

    async def execute(task, *args, **kwargs):
        calls.append(task.input["tool_arguments"])
        return {"success": True, "output": {"items": [{"id": "c1"}]}}

    runtime = SimpleNamespace(mission_system=SimpleNamespace(update_task=update_task, update_status=update_status),
                              _execute_task=execute)
    plan = ExecutionPlan(plan_id="p", mission_id="m", tasks=tasks, parallel_groups=[],
                         estimated_duration_seconds=0, rationale="")
    results = await TessOrchestrator._execute_plan(runtime, "m", plan, None, "c", [],
                                                  domain="general", user_roles=frozenset())
    assert len(calls) == expected_calls
    if expected_calls == 2:
        assert calls[1] == {"limit": 2, "id": "c1"}
        assert "id" not in tasks[1].input["tool_arguments"]
    else:
        assert results[-1]["success"] is False
        assert updates[-1][1] == ExecutionStatus.FAILED


def test_malformed_model_output_returns_no_plan():
    agent = PlanningLLMAgent.__new__(PlanningLLMAgent)
    plan = agent._from_structured({"goal": "read", "steps": [{"argument_bindings": "invalid"}]}, "fake", False)
    assert plan.steps == []
