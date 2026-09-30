"""CaseManagementAgent — suivi dossiers juridiques."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

case_management_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="case-management-agent",
        name="CaseManagementAgent",
        domain="juridique",
        description="Suivi dossiers, échéances procédurales et documents associés.",
        permissions=["legal:read", "case:read"],
        tools=[
            "case_status",
            "case_timeline",
            "document_checklist",
            "deadline_reminder",
        ],
        scope=["juridique", "case_management"],
        risk_level="HIGH",
        keywords=[
            "dossier", "case", "procédure", "échéance", "audience",
            "tribunal", "suivi juridique", "document juridique",
        ],
        accept_message=(
            "CaseManagementAgent prépare un suivi de dossier "
            "(Phase 0 — sans accès aux dossiers confidentiels)."
        ),
    )
)
