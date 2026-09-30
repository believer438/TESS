"""DroneAgent — drones autorisés pour inspection et cartographie (Phase 0 stub)."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

drone_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="drone-agent",
        name="DroneAgent",
        domain="drone",
        description=(
            "Coordination de drones autorisés : inspection, cartographie, "
            "recherche et infrastructure (Phase 0 — contrôle réglementaire requis)."
        ),
        permissions=["drone:read", "drone:mission", "drone:telemetry"],
        tools=[
            "drone_registry",
            "flight_plan",
            "aerial_imagery",
            "inspection_report",
        ],
        scope=["drone", "geo", "infrastructure", "emergency"],
        risk_level="CRITICAL",
        priority_handling=["P0", "P1", "P2"],
        keywords=[
            "drone", "aérien", "vol", "inspection", "cartographie",
            "UAV", "télémétrie", "survol", "aérienne",
        ],
        can=[
            "consulter le registre de drones autorisés",
            "préparer un plan de vol avec validation humaine",
            "transmettre de la télémétrie pour cartographie",
        ],
        cannot=[
            "accéder directement aux intégrations ou bases externes",
            "confirmer achat, paiement, appel ou urgence (Phase 0)",
            "contourner PolicyEngine ou permissions",
            "exposer des secrets ou identifiants",
            "lancer un vol sans autorisation réglementaire et humaine",
        ],
        accept_message=(
            "DroneAgent prépare une mission drone "
            "(Phase 0 — aucun vol réel déclenché)."
        ),
    )
)
