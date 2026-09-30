"""DeliveryAgent — livraison et suivi colis."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

delivery_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="delivery-agent",
        name="DeliveryAgent",
        domain="commerce",
        description="Suivi livraison, estimation délais et points de retrait.",
        permissions=["commerce:read", "delivery:read"],
        tools=["track_delivery", "delivery_estimate", "pickup_points", "delivery_status"],
        scope=["commerce", "delivery", "logistics"],
        risk_level="MEDIUM",
        keywords=[
            "livraison", "delivery", "colis", "suivi", "tracking",
            "retrait", "livreur", "expédition", "délai",
        ],
        accept_message=(
            "DeliveryAgent prépare un suivi de livraison "
            "(Phase 0 — sans confirmation de réception)."
        ),
    )
)
