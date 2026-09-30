import { createAgentStub } from "../base/create-agent-stub.js";

export const orchestratorAgent = createAgentStub({
  id: "orchestrator-agent",
  name: "Orchestrator Agent",
  domain: "core",
  description: "Coordonne le routage multi-agents et la délégation de tâches.",
  permissions: ["core:orchestrate"],
  tools: ["route_intent", "delegate_task"],
  has_mini_orchestrator: true,
  keywords: ["tess", "aide", "help"],
  risk_level: "LOW",
  acceptMessage: "Orchestrateur: analyse de la demande et planification des agents.",
});

export const reasoningAgent = createAgentStub({
  id: "reasoning-agent",
  name: "Reasoning Agent",
  domain: "core",
  description: "Raisonnement logique, inférence et résolution de problèmes.",
  permissions: ["core:reason"],
  tools: ["analyze", "infer"],
  keywords: ["pourquoi", "comment", "expliquer"],
  risk_level: "LOW",
});

export const planningAgent = createAgentStub({
  id: "planning-agent",
  name: "Planning Agent",
  domain: "core",
  description: "Planification de tâches et séquençage d'actions.",
  permissions: ["core:plan"],
  tools: ["create_plan", "schedule_task"],
  keywords: ["planifier", "plan", "organiser"],
  risk_level: "LOW",
});

export const securityAgent = createAgentStub({
  id: "security-agent",
  name: "Security Agent",
  domain: "core",
  description: "Évaluation des risques, authentification et contrôle d'accès.",
  permissions: ["core:security"],
  tools: ["assess_risk", "verify_identity"],
  keywords: ["sécurité", "security", "accès"],
  risk_level: "MEDIUM",
});

export const auditAgent = createAgentStub({
  id: "audit-agent",
  name: "Audit Agent",
  domain: "core",
  description: "Traçabilité, journalisation et conformité des opérations.",
  permissions: ["core:audit"],
  tools: ["log_action", "generate_audit_report"],
  keywords: ["audit", "historique", "trace"],
  risk_level: "LOW",
});

export const supervisorAgent = createAgentStub({
  id: "supervisor-agent",
  name: "Supervisor Agent",
  domain: "core",
  description: "Supervision globale, escalade humaine et fallback.",
  permissions: ["core:supervise"],
  tools: ["escalate", "monitor_mission"],
  keywords: ["superviseur", "escalade", "humain"],
  risk_level: "MEDIUM",
  has_mini_orchestrator: true,
});
