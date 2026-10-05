"""Tests de l'agent de connaissance locale de Goma."""

import pytest

from agents.base.agent import AgentHandleInput
from agents.ville.local_knowledge_agent import LocalKnowledgeAgent
from core.city.service import CityKnowledgeService
from core.knowledge.local_graph import GomaLocalGraph


@pytest.mark.asyncio
async def test_search_returns_sourced_goma_places() -> None:
    agent = LocalKnowledgeAgent(city_service=CityKnowledgeService(GomaLocalGraph()))

    result = await agent.handle(
        AgentHandleInput(
            intent="chercher le quartier Katindo",
            context={"query": "Katindo"},
            mission_id="m-local-1",
        )
    )

    assert result.status == "ACCEPTED"
    assert result.output["city"] == "Goma"
    assert result.output["mode"] == "PHASE0_SEED"
    assert result.output["source_policy"] == "local_graph_only"
    assert result.output["results"][0]["name"] == "Katindo"
    assert result.output["results"][0]["sources"]


@pytest.mark.asyncio
async def test_alias_resolution_does_not_claim_unknown_place() -> None:
    agent = LocalKnowledgeAgent(city_service=CityKnowledgeService(GomaLocalGraph()))

    result = await agent.handle(
        AgentHandleInput(
            intent="résoudre un alias local",
            context={"action": "resolve_alias", "query": "inconnu"},
            mission_id="m-local-2",
        )
    )

    assert result.status == "ACCEPTED"
    assert result.output["results"] == []
    assert result.output["verified"] is False
    assert "pas trouvé" in result.message


@pytest.mark.asyncio
async def test_health_exposes_knowledge_mode() -> None:
    agent = LocalKnowledgeAgent(city_service=CityKnowledgeService(GomaLocalGraph()))

    health = await agent.health()

    assert health["status"] == "healthy"
    assert health["mode"] == "PHASE0_SEED"
