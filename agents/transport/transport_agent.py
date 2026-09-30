"""TransportAgent — bus, moto-taxi, itinéraires transport public."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

transport_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="transport-agent",
        name="TransportAgent",
        domain="transport",
        description=(
            "Recherche d'itinéraires transport public, horaires bus, "
            "options moto-taxi et réservation de billets (Phase 0 — mock)."
        ),
        permissions=["transport:read", "transport:book"],
        tools=["search_bus", "track_vehicle", "book_ticket", "cancel_ticket"],
        scope=["transport", "mobility", "ville"],
        risk_level="MEDIUM",
        keywords=[
            "transport", "bus", "moto", "taxi", "billet",
            "ligne", "arrêt", "horaire", "véhicule", "navette",
        ],
        can=[
            "rechercher des lignes et horaires de transport",
            "estimer des temps de trajet multimodaux",
            "préparer une réservation avec confirmation utilisateur",
        ],
        accept_message=(
            "TransportAgent prépare une recherche transport "
            "(Phase 0 — aucune confirmation de réservation)."
        ),
    )
)
