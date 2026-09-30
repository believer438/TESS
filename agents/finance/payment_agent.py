"""PaymentAgent — paiements et demandes de paiement."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

payment_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="payment-agent",
        name="PaymentAgent",
        domain="finance",
        description="Préparation paiements, statut et demandes (PolicyEngine + confirmation).",
        permissions=["payment:read", "payment:request"],
        tools=[
            "create_payment_request",
            "payment_status",
            "payment_methods",
            "cancel_payment_request",
        ],
        scope=["finance", "payment"],
        risk_level="CRITICAL",
        keywords=[
            "paiement", "payment", "payer", "facture", "mobile money",
            "mpesa", "orange money", "transaction", "règlement",
        ],
        accept_message=(
            "PaymentAgent prépare une demande de paiement "
            "(Phase 0 — aucune confirmation de paiement réel)."
        ),
    )
)
