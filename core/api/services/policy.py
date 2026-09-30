"""Adaptateur Policy — PolicyEngine + PermissionEngine."""

from __future__ import annotations

from core.orchestrator.security import domain_to_scope
from core.policy.engine import ConfirmationLevel, PolicyContext, PolicyEngine
from core.security.permissions import PermissionAction, PermissionEngine, UserPrincipal

SENSITIVE_DOMAINS = frozenset(
    {"emergency", "medical", "banking", "legal", "communication"}
)


class PolicyService:
    """Évaluation permissions et risques — moteurs réels TESS Core."""

    def __init__(
        self,
        policy_engine: PolicyEngine | None = None,
        permission_engine: PermissionEngine | None = None,
    ) -> None:
        self._policy_engine = policy_engine or PolicyEngine()
        self._permission_engine = permission_engine or PermissionEngine()

    def _resolve_roles(self, user_permissions: list[str]) -> frozenset[str]:
        permissions = set(user_permissions)
        roles = {"user"}
        if "*" in permissions or any(p == "admin:*" for p in permissions):
            roles.add("admin")
        if any(p == "mission:*" or p.startswith("mission:") for p in permissions):
            roles.add("operator")
        if any(p == "emergency:*" or p.startswith("emergency:") for p in permissions):
            roles.add("emergency_operator")
        if any(p == "banking:*" or p.startswith("banking:") for p in permissions):
            roles.add("banking_user")
        return frozenset(roles)

    async def evaluate(
        self,
        action: str,
        agent_id: str,
        user_permissions: list[str],
        risk_level: str,
        domain: str,
        tool_id: str | None = None,
    ) -> dict:
        applied = ["base-access-control"]
        roles = self._resolve_roles(user_permissions)
        scope = domain_to_scope(domain)
        perm_action = action.split(":")[-1] if ":" in action else action

        perm_result = self._permission_engine.verify(
            UserPrincipal(user_id="gateway-user", roles=roles),
            PermissionAction(
                action=perm_action if perm_action != "process" else "invoke_agent",
                scope=scope,
                agent_id=agent_id,
                tool_id=tool_id,
            ),
        )

        if not perm_result.allowed:
            return {
                "allowed": False,
                "requires_confirmation": False,
                "requires_authentication": True,
                "requires_human_escalation": False,
                "reason": perm_result.reason,
                "applied_policies": [*applied, "deny-missing-permission"],
            }

        applied.append("permission-verified")

        decision = self._policy_engine.evaluate(
            PolicyContext(
                action=perm_action,
                agent_id=agent_id,
                user_id="gateway-user",
                user_role=next(iter(roles), "user"),
                authorized_roles=roles,
                domain=domain,
                tool_id=tool_id,
                risk_level=risk_level,
            )
        )

        applied.extend(decision.applied_policies)
        requires_confirmation = decision.confirmation_level not in (
            None,
            ConfirmationLevel.READ,
        )

        return {
            "allowed": decision.allowed,
            "requires_confirmation": requires_confirmation,
            "requires_authentication": decision.requires_authentication,
            "requires_human_escalation": decision.requires_human_escalation,
            "reason": decision.reason,
            "applied_policies": applied,
            "agent_id": agent_id,
            "tool_id": tool_id,
        }

    async def health(self) -> dict:
        return {
            "status": "ONLINE",
            "backend": "core/policy/engine + core/security/permissions",
            "policies_loaded": len(SENSITIVE_DOMAINS),
        }
