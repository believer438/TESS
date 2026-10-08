"""Tests contractuels agents Python Phase 0."""

import asyncio

import pytest

from agents.base.agent import AgentHandleInput
from agents.index import ALL_AGENTS, DEFAULT_TOOLS, register_all_agents, list_domains
from agents.ville.orchestrator import ville_orchestrator


EXPECTED_AGENT_COUNT = 47
EXPECTED_DOMAIN_COUNT = 19


def test_all_agents_count():
    assert len(ALL_AGENTS) == EXPECTED_AGENT_COUNT


def test_domains():
    domains = list_domains()
    assert len(domains) == EXPECTED_DOMAIN_COUNT
    assert "ville" in domains
    assert "education" in domains
    assert "commerce" in domains
    assert "maison" in domains
    assert "finance" in domains
    assert "juridique" in domains
    assert "communication" in domains
    assert "agriculture" in domains
    assert "transport" in domains
    assert "government" in domains
    assert "platform" in domains


@pytest.mark.asyncio
async def test_detail_agent_enrich_spec():
    from agents.platform.detail_agent import detail_agent

    result = await detail_agent.handle(
        AgentHandleInput(
            intent="agriculture-agent",
            context={"action": "enrich", "target_agent_id": "agriculture-agent"},
            mission_id="m-spec",
        )
    )
    assert result.status == "ACCEPTED"
    assert result.output["exists"] is True
    assert "enriched_spec" in result.output


def test_registry_register():
    registry = register_all_agents()
    assert len(registry.list_definitions()) == EXPECTED_AGENT_COUNT


def test_no_duplicate_ids():
    ids = [a.definition.id for a in ALL_AGENTS]
    assert len(ids) == len(set(ids))


def test_agents_have_can_cannot():
    for agent in ALL_AGENTS:
        d = agent.definition
        assert len(d.can) >= 1, f"{d.id} missing can"
        assert len(d.cannot) >= 1, f"{d.id} missing cannot"


def test_tools_reference_valid_agents():
    agent_ids = {a.definition.id for a in ALL_AGENTS}
    for tool in DEFAULT_TOOLS:
        for aid in tool.agent_ids:
            assert aid in agent_ids, f"Tool {tool.tool_id} references unknown agent {aid}"


@pytest.mark.asyncio
async def test_agent_handle_stub():
    agent = ALL_AGENTS[0]
    result = await agent.handle(
        AgentHandleInput(intent="test", context={}, mission_id="m-001")
    )
    assert result.status in ("ACCEPTED", "DELEGATED", "REJECTED")
    assert result.agent_id


@pytest.mark.asyncio
async def test_orchestrator_delegates():
    result = await ville_orchestrator.handle(
        AgentHandleInput(
            intent="trafic embouteillage route principale",
            context={"capability": "get_traffic_status"},
            mission_id="m-traffic",
        )
    )
    assert result.status == "DELEGATED"
    assert result.delegated_to is not None
    assert "traffic-agent" in result.delegated_to
