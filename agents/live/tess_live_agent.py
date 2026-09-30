"""TESSLiveAgent — flux vidéo autorisés et détection d'événements (Phase 0 stub)."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

tess_live_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="tess-live-agent",
        name="TESSLiveAgent",
        domain="live",
        description=(
            "Gestion de flux vidéo autorisés, détection d'événements visuels "
            "et partage supervisé (Phase 0 — détection ≠ certitude)."
        ),
        permissions=["live:read", "live:stream", "live:detect"],
        tools=[
            "stream_register",
            "event_detection",
            "vision_analysis",
            "live_gateway",
        ],
        scope=["live", "media", "city", "emergency"],
        risk_level="HIGH",
        priority_handling=["P0", "P1", "P2"],
        keywords=[
            "live", "vidéo", "stream", "caméra", "flux",
            "direct", "surveillance", "événement", "incident visuel",
        ],
        can=[
            "enregistrer un flux vidéo autorisé avec audit",
            "proposer une détection d'événement avec niveau de confiance",
            "router vers EmergencyAgent si événement critique probable",
        ],
        cannot=[
            "accéder directement aux intégrations ou bases externes",
            "confirmer achat, paiement, appel ou urgence (Phase 0)",
            "contourner PolicyEngine ou permissions",
            "exposer des secrets ou identifiants",
            "accéder à des caméras sans autorisation explicite",
            "affirmer un événement confirmé sans vérification",
        ],
        accept_message=(
            "TESSLiveAgent prépare une analyse de flux "
            "(Phase 0 — possible event uniquement, pas de confirmation)."
        ),
    )
)
