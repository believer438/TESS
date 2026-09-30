"""BankingAgent — services bancaires."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

banking_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="banking-agent",
        name="BankingAgent",
        domain="finance",
        description="Consultation soldes, transactions et historique bancaire (mock).",
        permissions=["banking:read"],
        tools=["check_balance", "transfer_funds", "payment_history", "account_info"],
        scope=["finance", "banking"],
        risk_level="HIGH",
        keywords=[
            "banque", "banking", "solde", "compte", "virement",
            "transaction", "historique", "épargne",
        ],
        accept_message=(
            "BankingAgent prépare une consultation bancaire "
            "(Phase 0 — aucun PIN, aucune confirmation de virement)."
        ),
    )
)
