"""Security Agent — décision déterministe avant toute action sensible."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus
from core.policy.engine import EmergencyLevel, PolicyContext, PolicyEngine
from core.security.input_safety import detect_prompt_injection, sanitize_untrusted_text
from core.types import RiskLevel

_CRITICAL_ACTIONS = {"alert_services", "contact_fire_department", "request_ambulance", "make_call"}
_HIGH_RISK_DOMAINS = {"emergency", "medical", "banking", "legal"}


@dataclass
class SecurityAgent(BaseAgent):
    """Autorité de contrôle : l'agent propose, la policy décide, l'audit trace."""

    event_bus: AsyncEventBus | None = None
    policy_engine: PolicyEngine = field(default_factory=PolicyEngine)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="security-agent", name="Security Agent", domain="core",
            description="Évaluation des risques, identité, permissions et policy.",
            permissions=["core:security"], tools=["assess_risk", "verify_identity", "check_permissions"],
            scope=["core", "security"],
            can=["évaluer le risque", "vérifier l'identité et le tenant", "exiger confirmation ou escalade"],
            cannot=["accorder des permissions permanentes", "contourner l'audit", "exécuter sans policy"],
            keywords=["sécurité", "security", "accès", "permission"], risk_level="MEDIUM",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        ctx = input.context
        domain = str(ctx.get("domain", "general")).lower()
        action = str(ctx.get("action", f"process:{domain}"))
        user_id = str(ctx.get("user_id", ""))
        tenant_id = str(ctx.get("tenant_id", ""))
        resource_tenant_id = str(ctx.get("resource_tenant_id", tenant_id))
        raw_text = str(ctx.get("raw_text", input.intent))
        checks: list[str] = []
        reasons: list[str] = []

        try:
            safe_text = sanitize_untrusted_text(raw_text)
        except (TypeError, ValueError) as exc:
            safe_text = ""
            reasons.append(str(exc))
        injection = bool(safe_text and detect_prompt_injection(safe_text))
        if injection:
            reasons.append("Tentative de contournement des instructions détectée")
        checks.append("input_safety")

        tenant_ok = bool(tenant_id and tenant_id == resource_tenant_id)
        if not tenant_ok:
            reasons.append("Accès inter-tenant refusé")
        checks.append("tenant_isolation")

        required = list(ctx.get("required_permissions", []))
        permission_ok, permission_reason = self._check_permissions(list(ctx.get("user_permissions", [])), required)
        if not permission_ok:
            reasons.append(permission_reason)
        checks.append("permission_check")

        identity_ok = bool(user_id) and str(ctx.get("actor_user_id", user_id)) == user_id
        if not identity_ok:
            reasons.append("Identité utilisateur absente ou incohérente")
        checks.append("identity_binding")

        risk = self._assess_risk(domain, action, safe_text or input.intent)
        emergency_value = str(ctx.get("emergency_level", "")).lower()
        emergency_level = EmergencyLevel(emergency_value) if emergency_value in {level.value for level in EmergencyLevel} else None
        policy = self.policy_engine.evaluate(PolicyContext(
            action=action, agent_id=self.definition.id, user_id=user_id,
            user_role=str(ctx.get("user_role", "user")),
            authorized_roles=frozenset(str(role) for role in ctx.get("authorized_roles", ["user"])),
            domain=domain, tool_id=str(ctx["tool_id"]) if ctx.get("tool_id") else None,
            emergency_level=emergency_level, risk_level=risk,
        ))
        checks.append("policy_engine")
        if not policy.allowed:
            reasons.append(policy.reason)

        requires_confirmation = policy.confirmation_level is not None and policy.confirmation_level.value != "read"
        confirmation_present = bool(ctx.get("confirmation_present", False))
        confirmation_ok = not requires_confirmation or confirmation_present
        if requires_confirmation and not confirmation_present:
            reasons.append("Confirmation explicite requise")
        checks.append("confirmation")

        allowed = not reasons and permission_ok and tenant_ok and identity_ok and not injection and policy.allowed and confirmation_ok
        requires_human = policy.requires_human_escalation or risk == "CRITICAL"
        decision_id = f"sec_{uuid4().hex}"
        output: dict[str, Any] = {
            "decision_id": decision_id, "allowed": allowed, "risk_level": risk,
            "requires_confirmation": requires_confirmation, "confirmation_present": confirmation_present,
            "requires_human_escalation": requires_human,
            "reason": "Action autorisée" if allowed else "; ".join(dict.fromkeys(reasons)),
            "applied_checks": checks,
            "policy": {"allowed": policy.allowed, "confirmation_level": policy.confirmation_level.value if policy.confirmation_level else None, "requires_authentication": policy.requires_authentication, "applied_policies": list(policy.applied_policies)},
            "actor": {"user_id": user_id, "tenant_id": tenant_id}, "mission_id": input.mission_id,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
        }
        await self.emit("agent.security.evaluated", input.correlation_id, {"decision": output, "mission_id": input.mission_id, "tool_id": ctx.get("tool_id")})
        return AgentHandleResult(agent_id=self.definition.id, status="ACCEPTED" if allowed else "REJECTED", message=output["reason"], output=output)

    def _assess_risk(self, domain: str, action: str, intent: str) -> RiskLevel:
        lower = intent.lower()
        if domain in _HIGH_RISK_DOMAINS or action in _CRITICAL_ACTIONS:
            return "CRITICAL" if any(k in lower for k in ("incendie", "fire", "mort", "sang")) else "HIGH"
        if any(k in lower for k in ("urgence", "emergency", "ambulance")):
            return "HIGH"
        return "MEDIUM" if domain in ("commerce", "home") else "LOW"

    def _check_permissions(self, user_permissions: list[str], required: list[str]) -> tuple[bool, str]:
        if not required:
            return True, "Aucune permission spécifique requise."
        granted = set(user_permissions)
        for permission in required:
            namespace = permission.split(":", 1)[0]
            if permission not in granted and f"{namespace}:*" not in granted and "admin:*" not in granted:
                return False, f"Permission manquante: {permission}"
        return True, "Permissions satisfaites."
