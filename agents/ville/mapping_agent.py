"""MappingAgent — cartographie et POI."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

mapping_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="mapping-agent",
        name="MappingAgent",
        domain="ville",
        description="Cartographie, géocodage, POI et tuiles cartographiques locales (Goma).",
        permissions=["mapping:read"],
        tools=["geocode", "search_poi", "get_map_tile", "reverse_geocode"],
        scope=["ville", "mapping", "geo"],
        risk_level="LOW",
        keywords=[
            "carte", "map", "lieu", "adresse", "géolocalisation",
            "poi", "quartier", "géographie", "coordonnées",
        ],
        accept_message=(
            "MappingAgent prépare une requête cartographique via les tools déclarés."
        ),
    )
)
