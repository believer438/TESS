"""FraudDetectionAgent — détection fraude et alertes."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

fraud_detection_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="fraud-detection-agent",
        name="FraudDetectionAgent",
        domain="finance",
        description="Analyse risque fraude, alertes et blocage préventif.",
        permissions=["fraud:read", "fraud:alert"],
        tools=[
            "analyze_transaction_risk",
            "fraud_alert",
            "block_suspicious_activity",
            "fraud_report",
        ],
        scope=["finance", "fraud", "security"],
        risk_level="CRITICAL",
        keywords=[
            "fraude", "fraud", "suspicion", "arnaque", "blocage",
            "alerte fraude", "transaction suspecte", "sécurité bancaire",
        ],
        accept_message=(
            "FraudDetectionAgent évalue le risque de fraude "
            "(Phase 0 — sans blocage automatique non validé)."
        ),
    )
)
