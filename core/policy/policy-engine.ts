import type { PolicyDecision, RiskLevel } from "../types/index.js";

export interface PolicyCheckInput {
  action: string;
  agent_id: string;
  tool_id?: string;
  user_permissions: string[];
  risk_level: RiskLevel;
  domain: string;
}

export interface PolicyEngine {
  evaluate(input: PolicyCheckInput): PolicyDecision;
}

const SENSITIVE_DOMAINS = new Set([
  "emergency",
  "medical",
  "banking",
  "legal",
  "communication",
]);

const HIGH_RISK_ACTIONS = new Set([
  "call_emergency",
  "transfer_funds",
  "share_medical_data",
  "send_mass_notification",
  "unlock_door",
]);

/** Policy Engine stub — règles déterministes Phase 0 */
export class DefaultPolicyEngine implements PolicyEngine {
  evaluate(input: PolicyCheckInput): PolicyDecision {
    const applied: string[] = ["base-access-control"];
    const isSensitiveDomain = SENSITIVE_DOMAINS.has(input.domain);
    const isHighRiskAction = HIGH_RISK_ACTIONS.has(input.action);
    const isCritical = input.risk_level === "CRITICAL" || input.risk_level === "HIGH";

    const hasPermission = input.user_permissions.some(
      (p) => p === "*" || p === `${input.domain}:*` || p === input.action
    );

    if (!hasPermission) {
      return {
        allowed: false,
        requires_confirmation: false,
        requires_authentication: true,
        requires_human_escalation: false,
        reason: "Permission insuffisante pour cette action",
        applied_policies: [...applied, "deny-missing-permission"],
      };
    }

    applied.push("allow-with-conditions");

    return {
      allowed: true,
      requires_confirmation: isSensitiveDomain || isHighRiskAction || isCritical,
      requires_authentication: isSensitiveDomain,
      requires_human_escalation:
        input.risk_level === "CRITICAL" && input.domain === "emergency",
      reason: isSensitiveDomain
        ? "Domaine sensible — confirmation requise"
        : "Action autorisée",
      applied_policies: applied,
    };
  }
}
