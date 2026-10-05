from datetime import UTC, datetime, timedelta

import pytest

from agents.communication.reminder_agent import ReminderAgent
from agents.base.agent import AgentHandleInput
from core.tasks.reminders import ReminderService


@pytest.mark.asyncio
async def test_reminder_agent_creates_relative_reminder() -> None:
    service = ReminderService()
    agent = ReminderAgent()
    agent.bind_reminder_service(service)
    result = await agent.handle(
        AgentHandleInput(
            intent="Rappelle-moi de vérifier le dossier dans 10 minutes",
            context={"user_id": "u-1", "capability": "process_intent"},
            mission_id="mission-1",
            correlation_id="corr-1",
        )
    )
    assert result.status == "ACCEPTED"
    assert result.output and result.output["provider_state"] == "LOCAL_SERVICE"
    reminders = await service.list_for_user("u-1")
    assert len(reminders) == 1
    assert reminders[0].mission_id == "mission-1"
    assert reminders[0].message == "vérifier le dossier"
    assert reminders[0].due_at > datetime.now(UTC)


@pytest.mark.asyncio
async def test_reminder_agent_preserves_message_after_tomorrow_time() -> None:
    service = ReminderService()
    agent = ReminderAgent()
    agent.bind_reminder_service(service)
    result = await agent.handle(
        AgentHandleInput(
            intent="Rappelle-moi demain à 10h de tester TESS",
            context={"user_id": "u-1"},
            mission_id="mission-1",
            correlation_id="corr-1",
        )
    )

    assert result.status == "ACCEPTED"
    reminders = await service.list_for_user("u-1")
    assert reminders[0].message == "tester TESS"


@pytest.mark.asyncio
async def test_reminder_agent_requests_missing_due_date() -> None:
    service = ReminderService()
    agent = ReminderAgent()
    agent.bind_reminder_service(service)
    result = await agent.handle(
        AgentHandleInput(
            intent="Rappelle-moi de vérifier le dossier",
            context={"user_id": "u-1"},
            mission_id="mission-1",
        )
    )
    assert result.status == "REJECTED"
    assert result.output == {"requires_user_input": True, "next_question": "À quel moment dois-je te rappeler ?", "provider_state": "LOCAL_SERVICE"}
    assert await service.list_for_user("u-1") == []
