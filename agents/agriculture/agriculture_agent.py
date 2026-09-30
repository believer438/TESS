"""AgricultureAgent — agriculture, cultures et conseils agricoles locaux."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

agriculture_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="agriculture-agent",
        name="AgricultureAgent",
        domain="agriculture",
        description=(
            "Conseils agricoles, cultures, saisons et alertes météo agricoles "
            "pour la région de Goma (Phase 0 — information uniquement)."
        ),
        permissions=["agriculture:read", "agriculture:advise"],
        tools=["crop_calendar", "weather_agri", "soil_info", "market_prices"],
        scope=["agriculture", "rural", "weather"],
        risk_level="LOW",
        keywords=[
            "agriculture", "ferme", "culture", "récolte", "semis",
            "plantation", "élevage", "champ", "saison", "engrais",
        ],
        can=[
            "fournir des informations agricoles générales",
            "croiser météo locale et calendrier cultural",
            "orienter vers des sources agricoles autorisées",
        ],
        accept_message=(
            "AgricultureAgent prépare des conseils agricoles "
            "(Phase 0 — sans recommandation chimique ni vente)."
        ),
    )
)
