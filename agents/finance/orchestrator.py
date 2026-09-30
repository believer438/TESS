"""Mini-orchestrateur domaine Finance."""

from agents.base.mini_orchestrator import MiniOrchestrator
from agents.finance.banking_agent import banking_agent
from agents.finance.payment_agent import payment_agent
from agents.finance.fraud_detection_agent import fraud_detection_agent

finance_orchestrator = MiniOrchestrator(
    _id="finance-orchestrator",
    _name="FinanceOrchestrator",
    _domain="finance",
    _description=(
        "Coordonne BankingAgent, PaymentAgent et FraudDetectionAgent."
    ),
    _sub_agents=[banking_agent, payment_agent, fraud_detection_agent],
    _permissions=["finance:read", "finance:coordinate", "banking:read"],
    _scope=["finance", "banking", "payment"],
    _keywords=[
        "finance", "banque", "paiement", "fraude", "virement",
        "compte", "argent", "mobile money",
    ],
    _risk_level="CRITICAL",
)
