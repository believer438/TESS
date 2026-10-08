import pytest

from agents.base.agent import AgentHandleInput
from agents.core.reasoning_agent import ReasoningAgent
from core.intelligence.types import ReasoningResult, ReasoningStep


class CognitiveReasoner:
    async def reason(self, query: str, *, context: dict) -> ReasoningResult:
        return ReasoningResult(
            conclusion=f"Analyse du modèle: {query}",
            steps=[ReasoningStep(step_id="step_1", thought="", evidence=["fait fourni par le modèle"])],
            confidence=0.8,
            provider="test-model",
            fallback=False,
        )


@pytest.mark.asyncio
async def test_reasoning_agent_produces_structured_safe_analysis():
    result = await ReasoningAgent(reasoner=CognitiveReasoner()).handle(AgentHandleInput(intent="Pourquoi y a-t-il un incendie rue de l'Avenue ?", context={"credentials": "secret"}, mission_id="m2"))
    assert result.status == "ACCEPTED"
    assert result.output["conclusion"].startswith("Analyse du modèle")
    assert result.output["reasoning_chain"] == ["fait fourni par le modèle"]
    assert 0 <= result.output["confidence"] <= 1
    assert "thought" not in str(result.output)


@pytest.mark.asyncio
async def test_reasoning_agent_rejects_empty_input():
    result = await ReasoningAgent().handle(AgentHandleInput(intent="   ", context={}, mission_id="m2"))
    assert result.status == "REJECTED"
