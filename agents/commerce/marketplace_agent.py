"""MarketplaceAgent — places de marché et vendeurs."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

marketplace_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="marketplace-agent",
        name="MarketplaceAgent",
        domain="commerce",
        description="Marketplace locale, vendeurs, catégories et vitrines.",
        permissions=["commerce:read"],
        tools=["list_vendors", "browse_categories", "vendor_profile", "marketplace_search"],
        scope=["commerce", "marketplace"],
        risk_level="MEDIUM",
        keywords=[
            "marketplace", "marché", "vendeur", "boutique", "catalogue",
            "place de marché", "artisan", "commerçant",
        ],
        accept_message=(
            "MarketplaceAgent explore le catalogue marketplace "
            "(Phase 0 — sans confirmation d'achat)."
        ),
    )
)
