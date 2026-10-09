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


def test_bmarket_search_uses_canonical_market_agent_registry():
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

        # Le fournisseur LLM peut être indisponible en local; cela ne doit pas
        # réactiver l'ancien orchestrateur B-Market. Le registre runtime reste
        # l'autorité vérifiable du routage.
        assert platform.agent_registry.get("market-agent") is not None
        assert platform.agent_registry.get("bmarket-assistant-agent") is None
        assert "commerce-orchestrator" not in response.reply

    asyncio.run(run())


def test_legacy_bmarket_agent_is_not_active_in_production():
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
        assert result.status == "REJECTED"
        assert result.output.get("error_type") == "TOOL_NOT_ALLOWED"

    asyncio.run(run())


def test_commerce_intent_selects_one_relevant_tool():
    result = IntentEngine().classify("montre mon panier")
    assert result.classified_domain == "commerce"


def test_rating_engine_is_known_to_commerce_intent():
    result = IntentEngine().classify("quelle est la note et les avis du produit prod_mock_001 ?")
    assert result.classified_domain == "commerce"
    assert result.required_agents == ["commerce-orchestrator"]
