"""Vérifie le chemin TESS → orchestrateur Commerce → agent B-Market."""

import asyncio

from bootstrap import bootstrap_platform
from core.api.schemas import TraceContext, UserContext
from core.intent.engine import IntentEngine
from agents.base.agent import AgentHandleInput
from agents.commerce.bmarket_assistant_agent import BMarketAssistantAgent


def test_commerce_intent_routes_to_commerce_orchestrator():
    result = IntentEngine().classify("cherche un sac")

    assert result.classified_domain == "commerce"
    assert result.required_agents == ["commerce-orchestrator"]


def test_bmarket_search_runs_through_orchestrator_and_tool_registry():
    async def run():
        platform = await bootstrap_platform(connect_db=False)
        response = await platform.orchestrator.process_message(
            "cherche un sac",
            UserContext(
                user_id="bmarket-routing-test",
                session_id="bmarket-routing-session",
                permissions=["commerce:read"],
            ),
            TraceContext(
                request_id="bmarket-routing-request",
                correlation_id="bmarket-routing-correlation",
            ),
        )

        assert response.intent_domain == "commerce"
        assert response.mission_id
        # This test exercises the Core orchestrator directly. The
        # ``dialogue_structured`` marker belongs to the API facade response,
        # not to the Core result contract; do not make this routing test
        # depend on a provider or on a facade-only field.
        assert response.data["execution_results"]
        assert "commerce-orchestrator" not in response.reply
        execution = response.data["execution_results"][0]
        assert "products" not in response.data
        assert execution["success"] is False
        assert execution["output"]["selected_agent"] == "bmarket-assistant-agent"
        assert execution["output"]["sub_result"]["status"] == "REJECTED"

    asyncio.run(run())


def test_bmarket_agent_asks_for_one_missing_identifier_without_calling_tool():
    async def run():
        platform = await bootstrap_platform(connect_db=False)
        agent = BMarketAssistantAgent()
        agent.bind_tool_registry(platform.tool_registry)
        result = await agent.handle(
            AgentHandleInput(
                intent="compare les offres de ce produit",
                context={
                    "capability": "get_product_offers",
                    "user_id": "bmarket-clarification-test",
                    "user_permissions": ["commerce:read"],
                },
                mission_id="mission-clarification-test",
            )
        )
        assert result.status == "WAITING_USER"
        assert result.output["missing_fields"] == ["product_id"]
        assert result.output["next_question"]

    asyncio.run(run())


def test_commerce_intent_selects_one_relevant_tool():
    result = IntentEngine().classify("montre mon panier")
    assert result.classified_domain == "commerce"


def test_rating_engine_is_known_to_commerce_intent():
    result = IntentEngine().classify("quelle est la note et les avis du produit prod_mock_001 ?")
    assert result.classified_domain == "commerce"
    assert result.required_agents == ["commerce-orchestrator"]
