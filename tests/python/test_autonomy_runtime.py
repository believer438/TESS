import asyncio

import pytest

from core.autonomy import (
    AutonomyGatekeeper,
    AutonomyPlan,
    AutonomyStep,
    AutonomousRuntime,
    RetryableStepError,
    SecureAgentBus,
    SignedAgentMessage,
)
from core.types.common import RiskLevel


def test_autonomous_runtime_respects_dependencies_and_emits_outputs():
    asyncio.run(_test_autonomous_runtime_respects_dependencies_and_emits_outputs())


async def _test_autonomous_runtime_respects_dependencies_and_emits_outputs():
    runtime = AutonomousRuntime(gatekeeper=AutonomyGatekeeper())
    runtime.register("research-agent", lambda step, payload: asyncio.sleep(0, result={"found": payload["query"]}))
    runtime.register("writer-agent", lambda step, payload: asyncio.sleep(0, result={"text": payload["source"]}))
    plan = AutonomyPlan(
        mission_id="mission-1",
        steps=[
            AutonomyStep(step_id="research", agent_id="research-agent", action="search", payload={"query": "TESS"}),
            AutonomyStep(step_id="write", agent_id="writer-agent", action="draft", payload={"source": "research"}, depends_on=["research"]),
        ],
    )
    result = await runtime.execute(plan)
    assert result.status == "COMPLETED"
    assert result.outputs["write"] == {"text": "research"}


def test_critical_step_waits_for_human_and_kill_switch_stops_runtime():
    asyncio.run(_test_critical_step_waits_for_human_and_kill_switch_stops_runtime())


async def _test_critical_step_waits_for_human_and_kill_switch_stops_runtime():
    gatekeeper = AutonomyGatekeeper()
    runtime = AutonomousRuntime(gatekeeper=gatekeeper)
    runtime.register("execution-agent", lambda step, payload: asyncio.sleep(0, result={"executed": True}))
    waiting = await runtime.execute(AutonomyPlan(
        mission_id="mission-2",
        steps=[AutonomyStep(step_id="pay", agent_id="execution-agent", action="transfer", risk_level=RiskLevel.CRITICAL)],
    ))
    assert waiting.status == "WAITING_HUMAN"
    approval_id = waiting.approvals[0]
    await gatekeeper.approvals.decide(approval_id, approved=True, decided_by="operator-1")
    await gatekeeper.stop("incident", operator_id="operator-1")
    stopped = await runtime.execute(AutonomyPlan(
        mission_id="mission-3",
        steps=[AutonomyStep(step_id="safe", agent_id="execution-agent", action="read")],
    ))
    assert stopped.status == "STOPPED"


def test_secure_bus_rejects_replay_and_unauthorized_topic():
    asyncio.run(_test_secure_bus_rejects_replay_and_unauthorized_topic())


async def _test_secure_bus_rejects_replay_and_unauthorized_topic():
    bus = SecureAgentBus()
    bus.register_identity("a", "a" * 32, publish={"tasks"}, subscribe={"results"})
    bus.register_identity("b", "b" * 32, publish={"results"}, subscribe={"tasks"})
    received = []
    unsubscribe = bus.subscribe("b", "tasks", lambda message: received.append(message.payload))
    message = bus.sign(SignedAgentMessage(sender="a", topic="tasks", correlation_id="c", payload={"x": 1}))
    await bus.publish(message)
    assert received == [{"x": 1}]
    with pytest.raises(ValueError, match="Rejeu"):
        await bus.publish(message)
    with pytest.raises(PermissionError):
        await bus.publish(bus.sign(SignedAgentMessage(sender="a", topic="results", correlation_id="c")))
    unsubscribe()


def test_gatekeeper_lockdown_revokes_tokens_and_opens_circuit_after_failures():
    async def run():
        gatekeeper = AutonomyGatekeeper()
        token = await gatekeeper.issue_token("research-agent")
        assert gatekeeper.validate_token(token, "research-agent")
        for _ in range(3):
            gatekeeper.record_failure("research-agent")
        assert gatekeeper.circuit_open("research-agent")
        await gatekeeper.emergency_lockdown("incident", operator_id="security-operator")
        assert gatekeeper.lockdown
        assert not gatekeeper.validate_token(token, "research-agent")
        allowed, reason = gatekeeper.can_execute(RiskLevel.LOW, agent_id="research-agent")
        assert not allowed
        assert "DEFAULT DENY" in reason

    asyncio.run(run())


def test_runtime_checks_every_parallel_agent_circuit_before_execution():
    async def run():
        gatekeeper = AutonomyGatekeeper()
        for _ in range(3):
            gatekeeper.record_failure("blocked-agent")
        runtime = AutonomousRuntime(gatekeeper=gatekeeper)
        called = []

        async def handler(step, payload):
            called.append(step.agent_id)
            return {"ok": True}

        runtime.register("healthy-agent", handler)
        runtime.register("blocked-agent", handler)
        result = await runtime.execute(AutonomyPlan(
            mission_id="mission-circuit",
            steps=[
                AutonomyStep(step_id="first", agent_id="healthy-agent", action="read"),
                AutonomyStep(step_id="second", agent_id="blocked-agent", action="read"),
            ],
        ))

        assert result.status == "FAILED"
        assert "Circuit ouvert" in result.errors["second"]
        assert "blocked-agent" not in called

    asyncio.run(run())


def test_runtime_rejects_invalid_graph_and_external_call_budget_before_execution():
    async def run():
        runtime = AutonomousRuntime(gatekeeper=AutonomyGatekeeper())
        called = []

        async def handler(step, payload):
            called.append(step.step_id)
            return {"status": "SUCCESS", "verified": True}

        runtime.register("agent", handler)
        invalid_graph = await runtime.execute(AutonomyPlan(
            mission_id="mission-invalid-graph",
            steps=[AutonomyStep(
                step_id="step-1", agent_id="agent", action="read", depends_on=["missing"]
            )],
        ))
        over_budget = await runtime.execute(AutonomyPlan(
            mission_id="mission-external-budget",
            budget={"max_external_calls": 0},
            steps=[AutonomyStep(step_id="send", agent_id="agent", action="send_email")],
        ))

        assert invalid_graph.status == "REJECTED"
        assert "Dépendance inconnue" in invalid_graph.errors["plan"]
        assert over_budget.status == "REJECTED"
        assert "max_external_calls" in over_budget.errors["plan"]
        assert called == []

    asyncio.run(run())


def test_runtime_retries_only_explicit_internal_transient_failures():
    async def run():
        runtime = AutonomousRuntime(gatekeeper=AutonomyGatekeeper())
        calls = {"read": 0, "send": 0}

        async def handler(step, payload):
            calls[step.step_id] += 1
            if calls[step.step_id] == 1:
                raise RetryableStepError("service temporairement indisponible")
            return {"status": "SUCCESS", "verified": True}

        runtime.register("agent", handler)
        plan = AutonomyPlan(
            mission_id="mission-retry",
            budget={"max_retries_per_step": 1},
            steps=[AutonomyStep(step_id="read", agent_id="agent", action="read")],
        )
        completed = await runtime.execute(plan)

        external_plan = AutonomyPlan(
            mission_id="mission-external-retry",
            budget={"max_retries_per_step": 3},
            steps=[AutonomyStep(step_id="send", agent_id="agent", action="send_message")],
        )
        uncertain = await runtime.execute(external_plan)

        assert completed.status == "COMPLETED"
        assert calls["read"] == 2
        assert uncertain.status == "FAILED"
        assert "EXTERNAL_RETRY_REFUSED" in uncertain.errors["send"]
        assert calls["send"] == 1

    asyncio.run(run())
