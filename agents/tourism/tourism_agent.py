"""TourismAgent — tourisme, lieux d'intérêt et hébergement local."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

tourism_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="tourism-agent",
        name="TourismAgent",
        domain="tourism",
        description=(
            "Points d'intérêt, hébergements, activités touristiques "
            "et recommandations locales à Goma (Phase 0 — information)."
        ),
        permissions=["tourism:read", "tourism:recommend"],
        tools=["search_poi", "hotel_search", "activity_list", "local_guide"],
        scope=["tourism", "geo", "ville"],
        risk_level="LOW",
        keywords=[
            "tourisme", "visite", "hôtel", "hébergement", "attraction",
            "lac", "volcan", "excursion", "guide", "point d'intérêt",
        ],
        accept_message=(
            "TourismAgent prépare des recommandations touristiques "
            "(Phase 0 — sans réservation confirmée)."
        ),
    )
)
