from __future__ import annotations

import pytest

from agents.base.agent import AgentHandleInput
from agents.commerce.bmarket_assistant_agent import BMarketAssistantAgent
from agents.commerce.product_search_agent import ProductSearchAgent
from core.events.bus import AsyncEventBus, EventType
from core.registry.tool_registry import InMemoryToolRegistry
from core.types.common import ToolDefinition


@pytest.mark.asyncio
async def test_legacy_commerce_agents_execute_through_instrumented_registry() -> None:
    bus = AsyncEventBus()
    events = []
    bus.subscribe("*", events.append)
    registry = InMemoryToolRegistry(event_bus=bus)

    async def search(_user_id, _params, _context):
        return {
            "status": "SUCCESS",
            "verified": True,
            "mode": "PRODUCTION",
            "data": {"products": [{"product_id": "p-1"}]},
        }

    registry.register(
        ToolDefinition(
            tool_id="search_product",
            name="Search products",
            agent_ids=["bmarket-assistant-agent", "product-search-agent"],
            permissions=["commerce:read"],
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        ),
        handler=search,
    )

    bmarket = BMarketAssistantAgent()
    bmarket.bind_tool_registry(registry)
    bmarket_result = await bmarket.handle(
        AgentHandleInput(
            intent="Cherche une lampe",
            mission_id="mission-bmarket",
            correlation_id="corr-bmarket",
            context={
                "capability": "search_products",
                "user_id": "user-1",
                "user_permissions": ["commerce:read"],
            },
        )
    )

    product_search = ProductSearchAgent()
    product_search.bind_tool_registry(registry)
    product_result = await product_search.handle(
        AgentHandleInput(
            intent="lampe",
            mission_id="mission-product-search",
            correlation_id="corr-product-search",
            context={"user_id": "user-1", "user_permissions": ["commerce:read"]},
        )
    )

    assert bmarket_result.status == "COMPLETED"
    assert product_result.status == "COMPLETED"
    lifecycle = [
        event for event in events
        if event.event_type in {
            EventType.TOOL_EXECUTION_STARTED.value,
            EventType.TOOL_EXECUTION_FINISHED.value,
        }
    ]
    assert [event.event_type for event in lifecycle] == [
        EventType.TOOL_EXECUTION_STARTED.value,
        EventType.TOOL_EXECUTION_FINISHED.value,
        EventType.TOOL_EXECUTION_STARTED.value,
        EventType.TOOL_EXECUTION_FINISHED.value,
    ]
    assert [event.correlation_id for event in lifecycle] == [
        "corr-bmarket", "corr-bmarket", "corr-product-search", "corr-product-search"
    ]
    assert [event.payload["agent_id"] for event in lifecycle] == [
        "bmarket-assistant-agent",
        "bmarket-assistant-agent",
        "product-search-agent",
        "product-search-agent",
    ]
