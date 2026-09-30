"""InfrastructureAgent — réseaux urbains et travaux."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

infrastructure_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="infrastructure-agent",
        name="InfrastructureAgent",
        domain="ville",
        description=(
            "Infrastructure urbaine : eau, électricité, voirie, "
            "travaux publics et signalements."
        ),
        permissions=["infrastructure:read", "infrastructure:report"],
        tools=[
            "report_outage",
            "get_utility_status",
            "road_works_status",
            "infrastructure_incident",
        ],
        scope=["ville", "infrastructure", "utilities"],
        risk_level="MEDIUM",
        keywords=[
            "infrastructure", "électricité", "eau", "travaux",
            "panne", "coupure", "voirie", "route fermée", "égout",
        ],
        accept_message=(
            "InfrastructureAgent prépare un signalement ou une consultation "
            "(Phase 0 — sans confirmation de réparation)."
        ),
    )
)
