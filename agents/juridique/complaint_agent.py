"""ComplaintAgent — signalements et plaintes."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

complaint_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="complaint-agent",
        name="ComplaintAgent",
        domain="juridique",
        description="Signalement abus, plaintes formelles et orientation institutionnelle.",
        permissions=["legal:read", "complaint:file"],
        tools=["report_abuse", "file_complaint", "complaint_status", "institution_lookup"],
        scope=["juridique", "complaint"],
        risk_level="HIGH",
        keywords=[
            "plainte", "complaint", "signalement", "abus", "dénonciation",
            "réclamation", "harcelement", "violation",
        ],
        accept_message=(
            "ComplaintAgent prépare un signalement "
            "(Phase 0 — sans confirmation d'envoi institutionnel)."
        ),
    )
)
