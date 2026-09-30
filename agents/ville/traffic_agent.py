"""TrafficAgent — trafic routier et incidents."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

traffic_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="traffic-agent",
        name="TrafficAgent",
        domain="ville",
        description="Trafic routier, embouteillages, incidents et itinéraires alternatifs.",
        permissions=["traffic:read", "traffic:report"],
        tools=["get_traffic_status", "report_incident", "suggest_route"],
        scope=["ville", "traffic", "navigation"],
        risk_level="MEDIUM",
        keywords=[
            "trafic", "traffic", "embouteillage", "circulation",
            "route", "bouchon", "accident routier", "ralentissement",
        ],
        accept_message=(
            "TrafficAgent analyse l'état du trafic et prépare des suggestions "
            "d'itinéraire (Phase 0 — sans confirmation d'incident)."
        ),
    )
)
