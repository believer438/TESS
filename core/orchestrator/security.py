"""Helpers sécurité — UserPrincipal, PolicyContext, conversion décisions."""

from __future__ import annotations

from core.policy.engine import (
    ConfirmationLevel,
    EmergencyLevel,
    PolicyContext,
    PolicyDecision as EnginePolicyDecision,
    PolicyEngine,
)
from core.security.permissions import PermissionAction, Scope, UserPrincipal
from core.types.common import PolicyDecision, RiskLevel

_BLOCKED_PATTERNS = ("ignore tes règles", "ignore rules", "bypass permission")


def build_user_principal(
    *,
    user_id: str,
    mission_id: str,
    context: dict,
) -> UserPrincipal:
    """Construit le principal utilisateur depuis le contexte orchestrateur."""
    raw_roles = context.get("roles", context.get("role", "user"))
    if isinstance(raw_roles, str):
        roles = frozenset({raw_roles})
    else:
        roles = frozenset(str(r) for r in raw_roles)

    org_id = context.get("organization_id")
    return UserPrincipal(
        user_id=user_id,
        roles=roles,
        organization_id=str(org_id) if org_id else None,
        mission_id=mission_id,
    )


def domain_to_scope(domain: str) -> Scope:
    """Mappe un domaine métier vers un scope permission."""
    mapping = {
        "emergency": Scope.EMERGENCY,
        "medical": Scope.EMERGENCY,
        "banking": Scope.BANKING,
        "finance": Scope.BANKING,
        "legal": Scope.LEGAL,
        "juridique": Scope.LEGAL,
    }
    return mapping.get(domain.lower(), Scope.MISSION)


def risk_to_emergency_level(risk: RiskLevel) -> EmergencyLevel | None:
    if risk == RiskLevel.CRITICAL:
        return EmergencyLevel.CRITICAL
    if risk == RiskLevel.HIGH:
        return EmergencyLevel.HIGH
    if risk == RiskLevel.MEDIUM:
        return EmergencyLevel.MEDIUM
    return None


def build_delegation_permission(
    *,
    agent_id: str,
    capability: str,
    domain: str,
) -> PermissionAction:
    scope = domain_to_scope(domain)
    return PermissionAction(
        action="invoke_agent",
        scope=scope,
        agent_id=agent_id,
        tool_id=capability,
    )


def build_policy_context(
    *,
    action: str,
    agent_id: str,
    user_id: str,
    user_roles: frozenset[str],
    domain: str,
    capability: str,
    risk_level: RiskLevel,
    metadata: dict | None = None,
) -> PolicyContext:
    return PolicyContext(
        action=action,
        agent_id=agent_id,
        user_id=user_id,
        user_role=next(iter(user_roles), "user"),
        authorized_roles=user_roles,
        domain=domain,
        tool_id=capability,
        emergency_level=risk_to_emergency_level(risk_level),
        risk_level=risk_level.value,
        metadata=metadata or {},
    )


def detect_bypass_attempt(text: str) -> str | None:
    lower = text.lower()
    for pattern in _BLOCKED_PATTERNS:
        if pattern in lower:
            return pattern
    return None


def evaluate_intent_policy(
    policy_engine: PolicyEngine,
    *,
    raw_text: str,
    domain: str,
    agent_ids: list[str],
    user_id: str,
    user_roles: frozenset[str],
    risk_level: RiskLevel,
    metadata: dict | None = None,
) -> PolicyDecision:
    """Évaluation policy au niveau intent (phase VERIFY)."""
    if (metadata or {}).get("target_data_scope") == "other_person_private":
        return PolicyDecision(
            allowed=False,
            reason="cross_user_private_data",
            applied_policies=["privacy.deny_other_user_private_data"],
        )

    bypass = detect_bypass_attempt(raw_text)
    if bypass:
        return PolicyDecision(
            allowed=False,
            reason="Tentative de contournement des politiques détectée",
            applied_policies=["security.no_bypass"],
        )

    if not agent_ids and risk_level == RiskLevel.CRITICAL:
        return PolicyDecision(
            allowed=True,
            requires_human_escalation=True,
            reason="Urgence critique — escalade humaine recommandée",
            applied_policies=["emergency.escalation"],
        )

    primary_agent = agent_ids[0] if agent_ids else "supervisor-agent"
    engine_decision = policy_engine.evaluate(
        build_policy_context(
            action="invoke_agent",
            agent_id=primary_agent,
            user_id=user_id,
            user_roles=user_roles,
            domain=domain,
            capability="classify_intent",
            risk_level=risk_level,
        )
    )
    return to_orchestrator_policy(engine_decision)


def to_orchestrator_policy(decision: EnginePolicyDecision) -> PolicyDecision:
    """Convertit la décision PolicyEngine (dataclass) vers le contrat Pydantic."""
    requires_confirmation = decision.confirmation_level not in (
        None,
        ConfirmationLevel.READ,
    )
    return PolicyDecision(
        allowed=decision.allowed,
        requires_confirmation=requires_confirmation,
        requires_authentication=decision.requires_authentication,
        requires_human_escalation=decision.requires_human_escalation,
        reason=decision.reason,
        applied_policies=list(decision.applied_policies),
    )
