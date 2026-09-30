"""Agents domaine Commerce."""

from .marketplace_agent import marketplace_agent
from .bmarket_assistant_agent import bmarket_assistant_agent
from .product_search_agent import product_search_agent
from .order_agent import order_agent
from .delivery_agent import delivery_agent
from .orchestrator import commerce_orchestrator

COMMERCE_AGENTS = [
    marketplace_agent,
    bmarket_assistant_agent,
    product_search_agent,
    order_agent,
    delivery_agent,
    commerce_orchestrator,
]

__all__ = [
    "COMMERCE_AGENTS",
    "marketplace_agent",
    "bmarket_assistant_agent",
    "product_search_agent",
    "order_agent",
    "delivery_agent",
    "commerce_orchestrator",
]
