"""MobilityAgent — transport public, vélo, parking."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

mobility_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="mobility-agent",
        name="MobilityAgent",
        domain="ville",
        description="Mobilité urbaine : transport public, vélo-partage, parking et multimodalité.",
        permissions=["mobility:read"],
        tools=[
            "get_transit_options",
            "bike_share_status",
            "parking_availability",
            "multimodal_route",
        ],
        scope=["ville", "mobility", "transport"],
        risk_level="LOW",
        keywords=[
            "bus", "métro", "transport", "mobilité", "mobility",
            "vélo", "parking", "stationnement", "taxi", "moto",
        ],
        accept_message=(
            "MobilityAgent recherche les options de mobilité disponibles "
            "(Phase 0 — données simulées via tools)."
        ),
    )
)
