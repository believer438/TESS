"""Contrat du registre métier canonique."""

import asyncio

from agents.canonical import CANONICAL_AGENTS
from agents.base.agent import AgentHandleInput
from bootstrap import EXPECTED_AGENT_COUNT, bootstrap_platform


def test_canonical_registry_has_exactly_four_business_agents():
    assert EXPECTED_AGENT_COUNT == 4
    assert [agent.definition.id for agent in CANONICAL_AGENTS] == [
        "support-agent", "city-agent", "market-agent", "bank-agent"
    ]


def test_production_bootstrap_does_not_activate_legacy_agents():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    assert platform.agent_count() == 4
    assert {d.id for d in platform.agent_registry.list_definitions()} == {
        "support-agent", "city-agent", "market-agent", "bank-agent"
    }


def test_canonical_agent_never_claims_external_success():
    result = asyncio.run(
        CANONICAL_AGENTS[3].handle(
            AgentHandleInput(
                intent="Quel est mon solde ?", context={}, mission_id="m-test"
            )
        )
    )
    assert result.output["action_executed"] is False
