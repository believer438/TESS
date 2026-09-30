"""AnalyticsAgent — analytics urbains et opérationnels (Phase 0 stub)."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

analytics_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="analytics-agent",
        name="AnalyticsAgent",
        domain="analytics",
        description=(
            "Agrégation de métriques missions, trafic, urgences et services "
            "(Phase 0 — séparé du système opérationnel, lecture seule)."
        ),
        permissions=["analytics:read", "analytics:aggregate"],
        tools=[
            "mission_metrics",
            "traffic_analytics",
            "emergency_analytics",
            "service_health_dashboard",
        ],
        scope=["analytics", "city", "operations"],
        risk_level="LOW",
        priority_handling=["P3", "P4"],
        keywords=[
            "analytics", "statistiques", "métriques", "tendances",
            "dashboard", "rapport", "analyse", "indicateurs",
        ],
        can=[
            "agréger des métriques anonymisées",
            "produire des tendances et rapports lecture seule",
            "alimenter les tableaux de bord opérationnels",
        ],
        cannot=[
            "accéder directement aux intégrations ou bases externes",
            "confirmer achat, paiement, appel ou urgence (Phase 0)",
            "contourner PolicyEngine ou permissions",
            "exposer des secrets ou identifiants",
            "modifier des données opérationnelles en temps réel",
        ],
        accept_message=(
            "AnalyticsAgent prépare une analyse agrégée "
            "(Phase 0 — données mock, sans impact opérationnel)."
        ),
    )
)
