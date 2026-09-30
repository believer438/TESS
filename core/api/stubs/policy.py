"""Stub Policy Engine — évaluation permissions et risques."""

SENSITIVE_DOMAINS = frozenset(
    {"emergency", "medical", "banking", "legal", "communication"}
)
HIGH_RISK_ACTIONS = frozenset(
    {
        "call_emergency",
        "transfer_funds",
        "share_medical_data",
        "send_mass_notification",
        "unlock_door",
    }
)


class PolicyStub:
    """Règles déterministes Phase 0 — alignées sur core/policy/policy-engine.ts."""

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
        is_sensitive = domain in SENSITIVE_DOMAINS
        is_high_risk = action in HIGH_RISK_ACTIONS
        is_critical = risk_level in ("CRITICAL", "HIGH")

        has_permission = any(
            p == "*" or p == f"{domain}:*" or p == action for p in user_permissions
        )

        if not has_permission:
            return {
                "allowed": False,
                "requires_confirmation": False,
                "requires_authentication": True,
                "requires_human_escalation": False,
                "reason": "Permission insuffisante pour cette action",
                "applied_policies": [*applied, "deny-missing-permission"],
            }

        applied.append("allow-with-conditions")

        return {
            "allowed": True,
            "requires_confirmation": is_sensitive or is_high_risk or is_critical,
            "requires_authentication": is_sensitive,
            "requires_human_escalation": risk_level == "CRITICAL" and domain == "emergency",
            "reason": (
                "Domaine sensible — confirmation requise"
                if is_sensitive
                else "Action autorisée"
            ),
            "applied_policies": applied,
            "agent_id": agent_id,
            "tool_id": tool_id,
        }

    async def health(self) -> dict:
        return {"status": "ONLINE", "policies_loaded": len(SENSITIVE_DOMAINS)}
