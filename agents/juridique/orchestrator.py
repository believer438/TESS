"""Mini-orchestrateur domaine Juridique."""

from agents.base.mini_orchestrator import MiniOrchestrator
from agents.juridique.legal_agent import legal_agent
from agents.juridique.complaint_agent import complaint_agent
from agents.juridique.case_management_agent import case_management_agent

juridique_orchestrator = MiniOrchestrator(
    _id="juridique-orchestrator",
    _name="JuridiqueOrchestrator",
    _domain="juridique",
    _description=(
        "Coordonne LegalAgent, ComplaintAgent et CaseManagementAgent."
    ),
    _sub_agents=[legal_agent, complaint_agent, case_management_agent],
    _permissions=["juridique:read", "juridique:coordinate", "legal:read"],
    _scope=["juridique", "legal"],
    _keywords=[
        "juridique", "legal", "plainte", "dossier", "loi",
        "signalement", "avocat", "tribunal",
    ],
    _risk_level="HIGH",
)
