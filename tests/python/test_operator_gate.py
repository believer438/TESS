import asyncio

from core.autonomy.gatekeeper import AutonomyGatekeeper
from core.events.bus import AsyncEventBus, EventType
from core.mission.models import MissionTask
from core.mission.system import MissionSystem
from core.orchestrator.orchestrator import ProcessMessageInput, TessOrchestrator
from core.registry.agent_registry import AgentRegistry
from core.types.common import TraceContext


def test_operator_stop_blocks_task_dispatch_and_emits_audit_result():
    async def run():
        bus = AsyncEventBus()
        gatekeeper = AutonomyGatekeeper()
        await gatekeeper.stop("incident opérateur", operator_id="operator-1")
        orchestrator = TessOrchestrator(
            AgentRegistry(),
            MissionSystem(event_bus=bus),
            bus,
            gatekeeper=gatekeeper,
        )
        task_events = []
        results = []
        unsubscribe_task = bus.subscribe(EventType.AGENT_TASK, task_events.append)
        unsubscribe_result = bus.subscribe(EventType.AGENT_RESULT, results.append)
        task = MissionTask(
            mission_id="mission-stopped",
            task_id="task-stopped",
            capability="support.read",
            assigned_agent="support-agent",
        )
        request = ProcessMessageInput(
            text="Consulter une information",
            session_id="session-1",
            user_id="user-1",
            trace=TraceContext(request_id="request-1", correlation_id="correlation-1"),
        )

        result = await orchestrator._execute_task(
            task,
            task.mission_id,
            request,
            request.trace.correlation_id,
            [],
            domain="support",
            user_roles=frozenset({"user"}),
        )

        assert result["success"] is False
        assert "incident opérateur" in result["error"]
        assert task_events == []
        assert len(results) == 1
        unsubscribe_task()
        unsubscribe_result()

    asyncio.run(run())
