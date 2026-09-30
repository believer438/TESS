"""LegalAgent — orientation juridique RDC."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

legal_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="legal-agent",
        name="LegalAgent",
        domain="juridique",
        description=(
            "Orientation juridique, information légale et recherche de textes (RDC). "
            "Ne se substitue pas à un avocat."
        ),
        permissions=["legal:read"],
        tools=["legal_guidance", "legal_search", "find_lawyer", "jurisdiction_check"],
        scope=["juridique", "legal"],
        risk_level="HIGH",
        keywords=[
            "juridique", "legal", "loi", "droit", "avocat",
            "constitution", "procédure", "tribunal", "rdc",
        ],
        accept_message=(
            "LegalAgent prépare une orientation juridique "
            "(Phase 0 — information générale, pas de représentation légale)."
        ),
    )
)
