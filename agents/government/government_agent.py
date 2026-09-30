"""GovernmentAgent — services publics, démarches administratives."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

government_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="government-agent",
        name="GovernmentAgent",
        domain="government",
        description=(
            "Orientation vers services publics, démarches administratives "
            "et signalements civiques (Phase 0 — sans décision institutionnelle)."
        ),
        permissions=["government:read", "government:report"],
        tools=[
            "find_public_service",
            "procedure_lookup",
            "civic_report",
            "institution_directory",
        ],
        scope=["government", "civic", "administration"],
        risk_level="HIGH",
        keywords=[
            "gouvernement", "administration", "mairie", "service public",
            "démarche", "document", "institution", "signalement", "civil",
        ],
        can=[
            "expliquer des procédures administratives générales",
            "identifier le service public compétent",
            "préparer un signalement civique documenté",
        ],
        cannot=[
            "accéder directement aux intégrations ou bases externes",
            "confirmer achat, paiement, appel ou urgence (Phase 0)",
            "contourner PolicyEngine ou permissions",
            "exposer des secrets ou identifiants",
            "prendre une décision administrative à la place d'une institution",
        ],
        accept_message=(
            "GovernmentAgent prépare une orientation service public "
            "(Phase 0 — aucune transmission institutionnelle confirmée)."
        ),
    )
)
