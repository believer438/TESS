import asyncio

import pytest

from workflows.engine import StepResult, StepStatus, WorkflowEngine, WorkflowExecution
from core.orchestrator.orchestrator import (
    TessOrchestrator,
    _mission_type_from_intent,
    create_tess_core,
)
from core.mission.models import MissionType
from core.registry.agent_registry import AgentRegistry
from core.types.context_models import IntentResult, IntentSeverity
from core.types.common import RiskLevel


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


def test_completed_workflow_rejects_explicit_simulation():
    execution = WorkflowExecution(
        execution_id="exec-1",
        workflow_id="fire_incident",
        status="COMPLETED",
        step_results={
            "contact": StepResult(
                "contact",
                "fire-agent",
                "contact_fire_department",
                StepStatus.SUCCESS,
                output={"dispatched": True, "mode": "local_simulation", "verified": False},
            )
        },
    )
    assert TessOrchestrator._workflow_completion_is_verified(execution) is False


def test_completed_workflow_accepts_verified_read_only_result():
    execution = WorkflowExecution(
        execution_id="exec-2",
        workflow_id="traffic_query",
        status="COMPLETED",
        step_results={
            "traffic": StepResult(
                "traffic",
                "traffic-agent",
                "get_traffic_status",
                StepStatus.SUCCESS,
                output={"congestion": "moderate", "verified": True},
            )
        },
    )
    assert TessOrchestrator._workflow_completion_is_verified(execution) is True


def test_mission_type_comes_from_validated_intent_not_raw_text():
    assert _mission_type_from_intent("general_query") == MissionType.GENERAL
    assert _mission_type_from_intent("report_emergency") == MissionType.FIRE_EMERGENCY


def test_memory_retrieval_skips_greetings_but_keeps_safety_context():
    assert TessOrchestrator._should_retrieve_memory("salut") is False
    assert TessOrchestrator._should_retrieve_memory("comment ça va ?") is False
    assert TessOrchestrator._should_retrieve_memory(
        "mon mari a un couteau et je suis sous le lit"
    ) is True
    assert TessOrchestrator._should_retrieve_memory(
        "je veux retrouver les informations de mon dossier"
    ) is True
    assert TessOrchestrator._should_retrieve_memory(
        "TESS, donne-moi plus de détails sur toi"
    ) is True


@pytest.mark.asyncio
async def test_hypothetical_safety_capability_question_retrieves_runtime_knowledge():
    orchestrator = create_tess_core(
        AgentRegistry(),
        bootstrap_integrations=False,
    )

    class RecordingVectorStore:
        def __init__(self):
            self.calls = []

        async def search(self, query, *, namespace, top_k, min_score):
            self.calls.append((query, namespace, top_k, min_score))
            return []

    vector = RecordingVectorStore()
    orchestrator.memory.vector = vector

    await orchestrator._retrieve_relevant_memory(
        user_id="guest-user",
        query="Si je vous dis que je suis en danger, vous pouvez faire quoi ?",
        force_runtime_knowledge=True,
    )

    assert len(vector.calls) == 2


@pytest.mark.asyncio
async def test_real_safety_intake_still_skips_semantic_memory():
    orchestrator = create_tess_core(
        AgentRegistry(),
        bootstrap_integrations=False,
    )

    class FailingVectorStore:
        async def search(self, *args, **kwargs):
            raise AssertionError("semantic memory must not be queried for live intake")

    orchestrator.memory.vector = FailingVectorStore()

    result = await orchestrator._retrieve_relevant_memory(
        user_id="guest-user",
        query="Je suis en danger maintenant",
        force_runtime_knowledge=False,
    )

    assert result == []


@pytest.mark.asyncio
async def test_new_operational_wording_reaches_connected_classifier():
    orchestrator = create_tess_core(
        AgentRegistry(),
        bootstrap_integrations=False,
    )

    class RecordingClassifier:
        called = False

        async def classify(self, text, **kwargs):
            self.called = True
            return IntentResult(
                intent_id="intent-test",
                raw_text=text,
                intent_type="general_query",
                classified_domain="general",
                confidence=0.4,
                risk_level=RiskLevel.LOW,
                severity=IntentSeverity.INFO,
                action_requested=False,
            )

    classifier = RecordingClassifier()
    orchestrator._intent_classifier = classifier

    await orchestrator._classify_intent(
        "On avance comment avec cette situation ?",
        enriched_text="On avance comment avec cette situation ?",
        user_id="user-test",
    )

    assert classifier.called is True
