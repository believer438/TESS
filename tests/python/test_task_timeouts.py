"""Délais de délégation et état des missions incertaines."""

import asyncio
import threading
from types import SimpleNamespace

import pytest

from agents.base.agent import AgentDefinition, AgentHandleInput
from agents.canonical.agents import CanonicalAgent
from core.events.bus import AsyncEventBus, EventType
from core.mission.models import CreateMissionInput, MissionTask
from core.mission.system import MissionSystem
from core.orchestrator.orchestrator import TessOrchestrator
from core.orchestrator.planning_agent import ExecutionPlan
from core.tasks.execution import TaskOutcomeUnknown, execute_with_timeout
from core.types.common import ExecutionStatus, MissionStatus
from core.types.common import ToolDefinition


@pytest.mark.asyncio
async def test_timeout_does_not_wait_for_cancellation_resistant_operation() -> None:
    release = asyncio.Event()
    stopped = asyncio.Event()

    async def operation():
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            await release.wait()
        finally:
            stopped.set()

    with pytest.raises(TaskOutcomeUnknown):
        await execute_with_timeout(operation(), timeout_seconds=0.01)
    release.set()
    await asyncio.wait_for(stopped.wait(), timeout=1)


@pytest.mark.asyncio
async def test_sync_tool_does_not_block_the_event_loop() -> None:
    started, release, finished = threading.Event(), threading.Event(), threading.Event()

    class Registry:
        def get(self, tool_id):
            return ToolDefinition(tool_id=tool_id, name="Lecture", agent_ids=["reader"])

        def execute(self, *args, **kwargs):
            started.set()
            try:
                release.wait(timeout=3)
                return {"status": "SUCCESS", "verified": True}
            finally:
                finished.set()

    agent = CanonicalAgent(_definition=AgentDefinition(
        id="reader", name="Reader", domain="general", description="Lecture",
        permissions=[], tools=["read"], scope=[], can=[], cannot=[],
    ), _tool_registry=Registry())
    operation = asyncio.create_task(execute_with_timeout(agent.handle(AgentHandleInput(
        intent="Lire", mission_id="m", context={"capability": "read"},
    )), timeout_seconds=0.2))
    try:
        assert await asyncio.to_thread(started.wait, 1)
        with pytest.raises(TaskOutcomeUnknown):
            await operation
    finally:
        release.set()
        assert await asyncio.to_thread(finished.wait, 2)


@pytest.mark.asyncio
async def test_unknown_result_pauses_mission_and_preserves_wave_results() -> None:
    updates, statuses, executed = [], [], []

    async def update_task(mission_id, task_id, **kwargs):
        updates.append((task_id, kwargs["status"]))

    async def update_status(mission_id, status):
        statuses.append(status)

    async def execute(task, *args, **kwargs):
        executed.append(task.task_id)
        return {"outcome_unknown": True, "error": "timeout"} if task.task_id == "a" else {"success": True}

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
        ("a", ExecutionStatus.WAITING_EXTERNAL), ("b", ExecutionStatus.SUCCESS),
    ]
    assert statuses == [MissionStatus.WAITING_EXTERNAL_SERVICE]
    assert results[0]["outcome_unknown"]


@pytest.mark.asyncio
async def test_waiting_external_is_published_as_a_distinct_event() -> None:
    bus = AsyncEventBus()
    missions = MissionSystem(bus)
    mission = await missions.create(CreateMissionInput(
        title="Lecture", description="Lecture", user_id="u", intent_id="i",
    ))
    await missions.add_task(mission.mission_id, MissionTask(task_id="t"))
    await missions.update_task(mission.mission_id, "t", status=ExecutionStatus.WAITING_EXTERNAL)
    event = bus.get_history()[-1]
    assert event.event_type == EventType.TASK_WAITING_EXTERNAL
    assert event.payload["task_status"] == "WAITING_EXTERNAL"
