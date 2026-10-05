"""Tests de géocodage local vérifiable."""

import pytest

from agents.base.agent import AgentHandleInput
from agents.ville.mapping_agent import MappingAgent
from core.city.service import CityKnowledgeService
from core.knowledge.local_graph import GomaLocalGraph


@pytest.mark.asyncio
async def test_mapping_agent_geocodes_phrase_with_known_place() -> None:
    agent = MappingAgent(city_service=CityKnowledgeService(GomaLocalGraph()))

    result = await agent.handle(
        AgentHandleInput(
            intent="géocoder la destination",
            context={"query": "Hôpital Général de Goma"},
            mission_id="m-map-1",
        )
    )

    assert result.status == "ACCEPTED"
    assert result.output["verified"] is True
    assert result.output["results"][0]["latitude"] == -1.679
    assert result.output["results"][0]["sources"]


@pytest.mark.asyncio
async def test_mapping_agent_does_not_invent_unknown_coordinates() -> None:
    agent = MappingAgent(city_service=CityKnowledgeService(GomaLocalGraph()))

    result = await agent.handle(
        AgentHandleInput(
            intent="géocoder la destination",
            context={"query": "Adresse inconnue"},
            mission_id="m-map-2",
        )
    )

    assert result.status == "ACCEPTED"
    assert result.output["results"] == []
    assert result.output["verified"] is False
