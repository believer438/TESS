"""Policy Engine — règles déterministes pour confirmations et escalades."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ConfirmationLevel(StrEnum):
    """Niveaux de confirmation requis avant exécution."""

    READ = "read"
    WEAK = "weak"
    STRONG = "strong"
    FINANCIAL = "financial"
    CRITICAL = "critical"


class EmergencyLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class PolicyContext:
    """Contexte d'évaluation d'une action agent."""

    action: str
    agent_id: str
    user_id: str
    user_role: str
    authorized_roles: frozenset[str]
    domain: str = "general"
    tool_id: str | None = None
    transaction_amount: float | None = None
    transaction_threshold: float = 100.0
    emergency_level: EmergencyLevel | None = None
    risk_level: str = "LOW"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    """Décision produite par le Policy Engine."""

    allowed: bool
    confirmation_level: ConfirmationLevel | None
    requires_authentication: bool
    requires_human_escalation: bool
    emergency_workflow: bool
    reason: str
    applied_policies: tuple[str, ...]


class PolicyEngine:
    """Moteur de politiques déterministe — zero improvisation côté LLM."""

    DEFAULT_FINANCIAL_ACTIONS = frozenset(
        {"transfer_funds", "make_payment", "purchase", "withdraw", "pay_bill"}
    )

    def evaluate(self, context: PolicyContext) -> PolicyDecision:
        applied: list[str] = ["base-policy-v1"]

        # Règle: IF user_role != authorized THEN deny
        if context.user_role not in context.authorized_roles:
            return PolicyDecision(
                allowed=False,
                confirmation_level=None,
                requires_authentication=True,
                requires_human_escalation=False,
                emergency_workflow=False,
                reason=f"Rôle '{context.user_role}' non autorisé pour '{context.action}'",
                applied_policies=tuple(applied + ["deny-unauthorized-role"]),
            )

        applied.append("role-authorized")

        emergency_workflow = False
        confirmation: ConfirmationLevel | None = ConfirmationLevel.READ
        requires_auth = False
        requires_human = False
        reason = "Action autorisée avec confirmation minimale"

        # Règle: IF emergency = critical THEN emergency_workflow
        if context.emergency_level == EmergencyLevel.CRITICAL:
            emergency_workflow = True
            confirmation = ConfirmationLevel.CRITICAL
            requires_auth = True
            requires_human = True
            applied.append("emergency-critical-workflow")
            reason = "Urgence critique — workflow d'urgence et escalade humaine"

        # Règle: IF transaction > threshold THEN strong_auth (financial)
        elif self._is_financial(context):
            confirmation = ConfirmationLevel.FINANCIAL
            requires_auth = True
            applied.append("financial-action")
            reason = "Action financière — authentification financière requise"

            if (
                context.transaction_amount is not None
                and context.transaction_amount > context.transaction_threshold
            ):
                confirmation = ConfirmationLevel.STRONG
                applied.append("transaction-above-threshold")
                reason = (
                    f"Montant {context.transaction_amount} > seuil "
                    f"{context.transaction_threshold} — authentification forte"
                )

        elif context.risk_level in {"HIGH", "CRITICAL"}:
            confirmation = ConfirmationLevel.STRONG
            requires_auth = True
            applied.append("high-risk-level")
            reason = "Niveau de risque élevé — confirmation forte"

        elif context.domain in {"emergency", "medical", "legal", "banking"}:
            confirmation = ConfirmationLevel.WEAK
            requires_auth = True
            applied.append("sensitive-domain")
            reason = f"Domaine sensible '{context.domain}' — confirmation requise"

        return PolicyDecision(
            allowed=True,
            confirmation_level=confirmation,
            requires_authentication=requires_auth,
            requires_human_escalation=requires_human,
            emergency_workflow=emergency_workflow,
            reason=reason,
            applied_policies=tuple(applied),
        )

    def _is_financial(self, context: PolicyContext) -> bool:
        if context.action in self.DEFAULT_FINANCIAL_ACTIONS:
            return True
        if context.domain == "banking":
            return True
        if context.transaction_amount is not None and context.transaction_amount > 0:
            return True
        return False
