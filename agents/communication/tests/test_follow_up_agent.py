from agents.base.agent import AgentHandleInput
from agents.communication.follow_up_agent import FollowUpAgent
from core.events.bus import AsyncEventBus
from core.tasks.followups import FollowUpService


async def test_follow_up_agent_creates_service_item(tmp_path):
    bus = AsyncEventBus()
    service = FollowUpService(bus, path=tmp_path / "followups.json")
    agent = FollowUpAgent(bus)
    agent.bind_follow_up_service(service)
    result = await agent.handle(AgentHandleInput(
        intent="Préviens-moi quand cette tâche est terminée",
        mission_id="mission-1",
        correlation_id="corr-1",
        context={"user_id": "user-1"},
    ))
    assert result.status == "ACCEPTED"
    items = await service.list_for_user("user-1")
    assert len(items) == 1 and items[0].mission_id == "mission-1"
    await service.close()
