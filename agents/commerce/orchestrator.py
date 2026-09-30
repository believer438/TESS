"""Mini-orchestrateur domaine Commerce."""

from agents.base.mini_orchestrator import MiniOrchestrator
from agents.commerce.product_search_agent import product_search_agent
from agents.commerce.marketplace_agent import marketplace_agent
from agents.commerce.order_agent import order_agent
from agents.commerce.delivery_agent import delivery_agent
from agents.commerce.bmarket_assistant_agent import bmarket_assistant_agent

commerce_orchestrator = MiniOrchestrator(
    _id="commerce-orchestrator",
    _name="CommerceOrchestrator",
    _domain="commerce",
    _description=(
        "Coordonne ProductSearchAgent, MarketplaceAgent, "
        "OrderAgent et DeliveryAgent."
    ),
    _sub_agents=[
        bmarket_assistant_agent,
        product_search_agent,
        marketplace_agent,
        order_agent,
        delivery_agent,
    ],
    _permissions=["commerce:read", "commerce:coordinate"],
    _scope=["commerce"],
    _keywords=[
        "commerce", "acheter", "commande", "livraison", "produit",
        "marketplace", "boutique", "shop",
    ],
    _risk_level="HIGH",
)
