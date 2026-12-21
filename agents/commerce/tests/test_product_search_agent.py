import asyncio

from agents.base.agent import AgentHandleInput
from agents.commerce.product_search_agent import ProductSearchAgent
from core.integrations.connect import get_connect_service
from core.registry.platform import bootstrap_platform


def test_product_search_agent_reports_missing_catalog_without_fake_results(monkeypatch):
    monkeypatch.delenv("TESS_CONNECTOR_ECOMMERCE_API_URL", raising=False)

    async def run():
        registry = bootstrap_platform().tool_registry
        get_connect_service().connect("user-commerce-test", "ecommerce", auth_token_ref="test-ref")
        agent = ProductSearchAgent()
        agent.bind_tool_registry(registry)
        result = await agent.handle(
            AgentHandleInput(
                intent="sac",
                context={
                    "query": "sac",
                    "user_id": "user-commerce-test",
                    "user_permissions": ["commerce:read"],
                },
                mission_id="mission-commerce-test",
            )
        )
        assert result.status == "UNAVAILABLE"
        assert result.output["mode"] == "MOCK"
        assert result.output["results"] == []
        assert result.output["verified"] is False
        assert result.output["status"] == "UNAVAILABLE"

    asyncio.run(run())


def test_product_search_agent_does_not_grant_itself_permissions():
    async def run():
        registry = bootstrap_platform().tool_registry
        agent = ProductSearchAgent()
        agent.bind_tool_registry(registry)
        result = await agent.handle(
            AgentHandleInput(
                intent="sac",
                context={"query": "sac", "user_id": "user-without-commerce-permission"},
                mission_id="mission-commerce-denied",
            )
        )
        assert result.status == "REJECTED"
        assert result.output["error_type"] == "PermissionError"

    asyncio.run(run())
