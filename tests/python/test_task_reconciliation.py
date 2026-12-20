"""Parcours de vérification et de reprise d'une mission interrompue."""

import asyncio

import pytest

from agents.tess_bootstrap import bootstrap_tess
from core.events.bus import EventType, create_event_envelope
from core.mission.models import CreateMissionInput, MissionTask
from core.mission.system import MissionSystem
from core.orchestrator.orchestrator import ProcessMessageInput
from core.tasks.reconciliation import TaskReconciler, TaskVerification, VerificationStatus
from core.types.common import ExecutionStatus, MissionStatus, TraceContext


async def interrupted_mission(system):
    mission = await system.create(CreateMissionInput(
        title="Lecture", description="Lire puis résumer", user_id="u", intent_id="i",
    ))
    await system.add_tasks(mission.mission_id, [
        MissionTask(task_id="read", capability="read", status=ExecutionStatus.WAITING_EXTERNAL),
        MissionTask(task_id="summary", capability="summarize", dependencies=["read"]),
    ])
    await system.update_status(mission.mission_id, MissionStatus.WAITING_EXTERNAL_SERVICE)
    return mission


@pytest.mark.asyncio
async def test_verified_result_allows_only_remaining_tasks_to_resume(monkeypatch) -> None:
    runtime = bootstrap_tess().orchestrator
    mission = await interrupted_mission(runtime.mission_system)
    calls, executed = [], []

    async def verify(request):
        calls.append(request.task.task_id)
        assert request.operation_key == f"{mission.mission_id}:read"
        return TaskVerification(status=VerificationStatus.SUCCESS, source_reference="report-1", output={"text": "ok"})

    async def execute(task, *args, **kwargs):
        executed.append(task.task_id)
        return {"success": True, "output": {"verified": True, "executed": True, "text": "résumé"}}

    runtime.task_reconciler.register("read", verify)
    monkeypatch.setattr(runtime, "_execute_task", execute)
    first, second = await asyncio.gather(*(
        runtime.task_reconciler.reconcile(mission.mission_id, "read", user_id="u") for _ in range(2)
    ))
    assert first.status == second.status == VerificationStatus.SUCCESS
    assert calls == ["read"]
    assert mission.status == MissionStatus.PLANNED
    result = await runtime.resume_reconciled_mission(mission.mission_id, ProcessMessageInput(
        text="reprendre", user_id="u", session_id="s",
        trace=TraceContext(request_id="r", correlation_id="c"),
    ), domain="general", user_roles=frozenset())
    assert executed == ["summary"]
    assert result["status"] == "COMPLETED"
    assert mission.tasks[0].result["source_reference"] == "report-1"
    with pytest.raises(ValueError, match="non prête"):
        await runtime.resume_reconciled_mission(mission.mission_id, ProcessMessageInput(
            text="reprendre", user_id="u", session_id="s",
            trace=TraceContext(request_id="r", correlation_id="c"),
        ), domain="general", user_roles=frozenset())


@pytest.mark.asyncio
async def test_unverified_or_unavailable_result_does_not_advance() -> None:
    system = MissionSystem()
    mission = await interrupted_mission(system)
    reconciler = TaskReconciler(system)
    assert (await reconciler.reconcile(mission.mission_id, "read", user_id="u")).status == VerificationStatus.UNAVAILABLE

    async def verify(_request):
        return TaskVerification(status=VerificationStatus.SUCCESS, output={"text": "sans référence"})

    reconciler.register("read", verify)
    assert (await reconciler.reconcile(mission.mission_id, "read", user_id="u")).status == VerificationStatus.UNAVAILABLE
    assert mission.tasks[0].status == ExecutionStatus.WAITING_EXTERNAL
    assert mission.status == MissionStatus.WAITING_EXTERNAL_SERVICE


@pytest.mark.asyncio
async def test_confirmed_failure_stops_mission() -> None:
    system = MissionSystem()
    mission = await interrupted_mission(system)
    reconciler = TaskReconciler(system)

    async def verify(_request):
        return TaskVerification(status=VerificationStatus.FAILURE, source_reference="report-2", message="Refus métier")

    reconciler.register("read", verify)
    await reconciler.reconcile(mission.mission_id, "read", user_id="u")
    assert mission.status == MissionStatus.FAILED
    assert mission.tasks[0].status == ExecutionStatus.FAILED


@pytest.mark.asyncio
async def test_pending_and_contradictory_results_leave_task_waiting() -> None:
    system = MissionSystem()
    mission = await interrupted_mission(system)
    reconciler = TaskReconciler(system)
    replies = iter([
        TaskVerification(status=VerificationStatus.PENDING),
        TaskVerification(status=VerificationStatus.SUCCESS, source_reference="r", output={"executed": False}),
    ])

    async def verify(_request):
        return next(replies)

    reconciler.register("read", verify)
    assert (await reconciler.reconcile(mission.mission_id, "read", user_id="u")).status == VerificationStatus.PENDING
    assert (await reconciler.reconcile(mission.mission_id, "read", user_id="u")).status == VerificationStatus.UNAVAILABLE
    assert mission.tasks[0].status == ExecutionStatus.WAITING_EXTERNAL


@pytest.mark.asyncio
async def test_external_result_event_reconciles_through_registered_verifier() -> None:
    runtime = bootstrap_tess().orchestrator
    mission = await interrupted_mission(runtime.mission_system)
    calls = []

    async def verify(request):
        calls.append(request.task.task_id)
        return TaskVerification(
            status=VerificationStatus.SUCCESS,
            source_reference="provider-record-7",
            output={"status": "accepted", "verified": True},
        )

    runtime.task_reconciler.register("read", verify)
    event = create_event_envelope(
        EventType.TASK_EXTERNAL_RESULT_AVAILABLE,
        "test-adapter",
        "corr-7",
        {"mission_id": mission.mission_id, "task_id": "read", "output": {"verified": True}},
    )
    await runtime.event_bus.publish(event)

    assert calls == ["read"]
    assert mission.tasks[0].status == ExecutionStatus.SUCCESS
    assert mission.tasks[0].result["source_reference"] == "provider-record-7"
    assert mission.status == MissionStatus.PLANNED

    # Redelivery uses the reconciled task state and does not repeat verification.
    await runtime.event_bus.publish(event, persist=False)
    assert calls == ["read"]


@pytest.mark.asyncio
async def test_external_result_event_ignores_unknown_or_nonwaiting_tasks() -> None:
    runtime = bootstrap_tess().orchestrator
    mission = await interrupted_mission(runtime.mission_system)
    calls = []

    async def verify(_request):
        calls.append(True)
        return TaskVerification(status=VerificationStatus.PENDING)

    runtime.task_reconciler.register("read", verify)
    await runtime.event_bus.publish(create_event_envelope(
        EventType.TASK_EXTERNAL_RESULT_AVAILABLE, "test-adapter", "corr",
        {"mission_id": mission.mission_id, "task_id": "missing"},
    ))
    await runtime.event_bus.publish(create_event_envelope(
        EventType.TASK_EXTERNAL_RESULT_AVAILABLE, "test-adapter", "corr",
        {"mission_id": "missing", "task_id": "read"},
    ))
    assert calls == []
    assert mission.status == MissionStatus.WAITING_EXTERNAL_SERVICE
