import pytest

from agents.base.agent import AgentHandleInput
from agents.core.reasoning_agent import ReasoningAgent


@pytest.mark.asyncio
async def test_reasoning_agent_produces_structured_safe_analysis():
    result = await ReasoningAgent().handle(AgentHandleInput(intent="Pourquoi y a-t-il un incendie rue de l'Avenue ?", context={"credentials": "secret"}, mission_id="m2"))
    assert result.status == "ACCEPTED"
    assert result.output["urgency_detected"] is True
    assert result.output["entities"]
    assert 0 <= result.output["confidence"] <= 1
    assert "thought" not in str(result.output)


@pytest.mark.asyncio
async def test_reasoning_agent_rejects_empty_input():
    result = await ReasoningAgent().handle(AgentHandleInput(intent="   ", context={}, mission_id="m2"))
    assert result.status == "REJECTED"
