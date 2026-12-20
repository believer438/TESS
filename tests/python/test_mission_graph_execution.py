"""Validation des plans et suivi des vagues de tâches."""

from types import SimpleNamespace

import pytest

from core.intelligence.types import PlanningStep
from core.mission.models import CreateMissionInput, MissionTask
from core.mission.system import MissionSystem
from core.mission.task_graph import TaskGraph
from core.orchestrator.orchestrator import TessOrchestrator
from core.orchestrator.planning_agent import ExecutionPlan
from core.types.common import ExecutionStatus, MissionPriority, MissionStatus


def test_graph_rejects_invalid_references_without_mutating() -> None:
    first = MissionTask(task_id="first")
    graph = TaskGraph([first])
    with pytest.raises(ValueError, match="dupliqués"):
        TaskGraph([first, first])
    with pytest.raises(ValueError, match="inconnues"):
        graph.add_task(MissionTask(task_id="second", dependencies=["missing"]))
    assert graph.tasks == [first]
    graph.add_task(MissionTask(task_id="second", dependencies=["first"]))
    assert [task.task_id for task in graph.get_ready_tasks()] == ["first"]


@pytest.mark.asyncio
async def test_batch_is_visible_as_a_complete_graph_to_listeners() -> None:
    system = MissionSystem()
    mission = await system.create(CreateMissionInput(
        title="Lecture", description="Lecture", user_id="u", intent_id="i",
    ))
    observed = []
    system.on_update(lambda current: observed.append(
        [task.task_id for task in system.get_task_graph(current.mission_id).topological_order()]
    ))
    await system.add_tasks(mission.mission_id, [
        MissionTask(task_id="second", dependencies=["first"]), MissionTask(task_id="first"),
    ])
    assert observed == [["first", "second"], ["first", "second"]]
    with pytest.raises(ValueError, match="inconnues"):
        await system.add_tasks(mission.mission_id, [MissionTask(task_id="bad", dependencies=["absent"])])
    assert len(mission.tasks) == 2


@pytest.mark.parametrize("steps", [
    [PlanningStep(step_id="a", action="read", dependencies=["b"]),
     PlanningStep(step_id="b", action="read", dependencies=["a"])],
    [PlanningStep(step_id="a", action="read"), PlanningStep(step_id="b", action="unknown")],
    [PlanningStep(step_id="a", action="read", dependencies=["missing"])],
])
def test_invalid_llm_plans_are_rejected_before_execution(steps) -> None:
    tasks = TessOrchestrator._materialize_llm_tasks(
        mission_id="m", intent="read", priority=MissionPriority.P3, steps=steps,
        allowed_agents={"reader"}, allowed_capabilities={"read"}, default_agent="reader",
    )
    assert tasks is None


@pytest.mark.asyncio
async def test_waiting_wave_records_every_result() -> None:
    updates = []
    statuses = []
    executed = []

    async def update_task(mission_id, task_id, **values):
        updates.append((task_id, values["status"]))

    async def update_status(mission_id, status):
        statuses.append(status)

    async def execute(task, *args, **kwargs):
        executed.append(task.task_id)
        return {"waiting_user": True} if task.task_id == "a" else {"success": True}

    runtime = SimpleNamespace(
        mission_system=SimpleNamespace(update_task=update_task, update_status=update_status),
        _execute_task=execute,
    )
    plan = ExecutionPlan(
        plan_id="p", mission_id="m", rationale="", estimated_duration_seconds=0,
        parallel_groups=[["a", "b"], ["c"]], tasks=[
            MissionTask(task_id="a"), MissionTask(task_id="b"),
            MissionTask(task_id="c", dependencies=["b"]),
        ],
    )
    results = await TessOrchestrator._execute_plan(
        runtime, "m", plan, None, "corr", [], domain="general", user_roles=frozenset(),
    )
    assert executed == ["a", "b"]
    assert updates == [
        ("a", ExecutionStatus.RUNNING), ("b", ExecutionStatus.RUNNING),
        ("a", ExecutionStatus.WAITING_APPROVAL), ("b", ExecutionStatus.SUCCESS),
    ]
    assert statuses == [MissionStatus.WAITING_HUMAN]
    assert len(results) == 2
