"""OrderAgent — préparation et suivi commandes."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

order_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="order-agent",
        name="OrderAgent",
        domain="commerce",
        description="Préparation, validation et suivi de commandes (sans paiement réel).",
        permissions=["commerce:read", "commerce:order"],
        tools=["prepare_order", "order_status", "cancel_order_request", "order_history"],
        scope=["commerce", "orders"],
        risk_level="HIGH",
        keywords=[
            "commande", "order", "panier", "cart", "achat",
            "annuler commande", "statut commande", "checkout",
        ],
        accept_message=(
            "OrderAgent prépare une opération de commande "
            "(Phase 0 — aucune confirmation d'achat réel)."
        ),
    )
)
