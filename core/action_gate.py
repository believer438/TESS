"""Point d'intégration — vérifie permissions + policy avant action agent."""

from __future__ import annotations

from dataclasses import dataclass

from core.audit.logger import AuditLogger, AuditResult
from core.policy.engine import PolicyContext, PolicyEngine
from core.security.permissions import PermissionAction, PermissionEngine, UserPrincipal


@dataclass(frozen=True, slots=True)
class ActionGateResult:
    allowed: bool
    reason: str
    policy_reason: str
    permission_reason: str


class ActionGate:
    """Zero trust gate — Permission → Policy → Audit."""

    def __init__(
        self,
        permission_engine: PermissionEngine,
        policy_engine: PolicyEngine,
        audit_logger: AuditLogger,
    ) -> None:
        self._permissions = permission_engine
        self._policy = policy_engine
        self._audit = audit_logger

    async def authorize(
        self,
        *,
        user: UserPrincipal,
        permission_action: PermissionAction,
        policy_context: PolicyContext,
        where: str,
        why: str,
        request_id: str,
        correlation_id: str,
    ) -> ActionGateResult:
        perm = self._permissions.verify(user, permission_action)
        if not perm.allowed:
            await self._audit.log_action(
                who=f"user:{user.user_id}",
                what=permission_action.action,
                where=where,
                why=why,
                which_agent=permission_action.agent_id,
                which_tool=permission_action.tool_id,
                result=AuditResult.DENIED,
                request_id=request_id,
                correlation_id=correlation_id,
                mission_id=user.mission_id,
            )
            return ActionGateResult(
                allowed=False,
                reason=perm.reason,
                policy_reason="",
                permission_reason=perm.reason,
            )

        policy = self._policy.evaluate(policy_context)
        if not policy.allowed:
            await self._audit.log_action(
                who=f"user:{user.user_id}",
                what=policy_context.action,
                where=where,
                why=why,
                which_agent=policy_context.agent_id,
                which_tool=policy_context.tool_id,
                result=AuditResult.DENIED,
                request_id=request_id,
                correlation_id=correlation_id,
                mission_id=user.mission_id,
            )
            return ActionGateResult(
                allowed=False,
                reason=policy.reason,
                policy_reason=policy.reason,
                permission_reason=perm.reason,
            )

        await self._audit.log_action(
            who=f"user:{user.user_id}",
            what=policy_context.action,
            where=where,
            why=why,
            which_agent=policy_context.agent_id,
            which_tool=policy_context.tool_id,
            result=AuditResult.PENDING,
            request_id=request_id,
            correlation_id=correlation_id,
            mission_id=user.mission_id,
            metadata={
                "confirmation_level": (
                    policy.confirmation_level.value if policy.confirmation_level else None
                ),
                "applied_policies": list(policy.applied_policies),
            },
        )
        return ActionGateResult(
            allowed=True,
            reason=policy.reason,
            policy_reason=policy.reason,
            permission_reason=perm.reason,
        )
