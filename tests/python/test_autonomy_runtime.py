import asyncio

import pytest

from core.autonomy import (
    AutonomyGatekeeper,
    AutonomyPlan,
    AutonomyStep,
    AutonomousRuntime,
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
