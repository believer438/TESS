"""Contrat du registre métier canonique."""

import asyncio

from agents.canonical import CANONICAL_AGENTS
from agents.base.agent import AgentHandleInput
from core.intelligence.capabilities import build_capability_catalog, compact_capability_catalog
from core.intelligence.agents.dialogue import DialogueLLMAgent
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


def test_canonical_agents_are_not_advertised_as_operational_services():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    catalog = build_capability_catalog(agent_registry=platform.agent_registry)

    support = next(
        agent
        for agent in catalog["registered_agents"]
        if agent["name"] == "SupportAgent"
    )
    assert support["implementation_status"] == "STUB"
    assert support["available_for_real_execution"] is False
    assert support["status"] == "UNAVAILABLE"

    question_catalog = compact_capability_catalog(
        catalog,
        query="SupportAgent sert à quoi ici ?",
    )
    assert question_catalog["agents"] == []
    assert question_catalog["registered_agents"][0]["name"] == "SupportAgent"
    answer = DialogueLLMAgent._grounded_capability_answer(
        text="SupportAgent sert à quoi ici ?",
        outcome={"capability_question": True, "information_need": "capability"},
        capabilities=question_catalog,
    )
    assert answer is not None
    assert "Assistance générale" in answer
    assert "composant provisoire" in answer
    assert "opérationnel" not in answer

    inventory_catalog = compact_capability_catalog(
        catalog,
        query="Qu'est-ce que tu peux faire ?",
    )
    inventory_catalog["platform_capabilities"] = [
        {
            "id": "conversation",
            "name": "Conversation TESS",
            "description": "Répondre à l'utilisateur.",
            "available_for_real_execution": True,
        }
    ]
    inventory = DialogueLLMAgent._grounded_capability_answer(
        text="Qu'est-ce que tu peux faire ?",
        outcome={"capability_question": True, "information_need": "capability"},
        capabilities=inventory_catalog,
    )
    assert inventory is not None
    assert "SupportAgent" not in inventory
    assert "CityAgent" not in inventory
    assert "MarketAgent" not in inventory
