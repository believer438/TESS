import type { TessCoreOrchestrator } from "../core/orchestrator/orchestrator.js";
import type { ToolDefinition } from "../core/types/index.js";

import {
  orchestratorAgent,
  reasoningAgent,
  planningAgent,
  securityAgent,
  auditAgent,
  supervisorAgent,
} from "./core/index.js";

import { emergencyAgent, fireAgent, medicalAgent } from "./emergency/index.js";
import { trafficAgent, mappingAgent, locationAgent } from "./traffic/index.js";
import {
  universityAgent,
  commerceAgent,
  bankingAgent,
  homeAgent,
  communicationAgent,
  legalAgent,
} from "./services/index.js";

export const ALL_AGENTS = [
  orchestratorAgent,
  reasoningAgent,
  planningAgent,
  securityAgent,
  auditAgent,
  supervisorAgent,
  emergencyAgent,
  fireAgent,
  medicalAgent,
  trafficAgent,
  mappingAgent,
  locationAgent,
  universityAgent,
  commerceAgent,
  bankingAgent,
  homeAgent,
  communicationAgent,
  legalAgent,
];

const DEFAULT_TOOLS: ToolDefinition[] = [
  {
    tool_id: "alert_services",
    name: "Alert Services",
    description: "Alerte les services d'urgence autorisés",
    agent_ids: ["emergency-agent", "fire-agent"],
    permissions: ["emergency:alert"],
    risk_level: "CRITICAL",
    confirmation_required: true,
    input_schema: { type: "object", properties: { location: { type: "string" } } },
    output_schema: { type: "object", properties: { reference: { type: "string" } } },
  },
  {
    tool_id: "get_traffic_status",
    name: "Traffic Status",
    description: "État du trafic sur un segment routier",
    agent_ids: ["traffic-agent"],
    permissions: ["traffic:read"],
    risk_level: "LOW",
    confirmation_required: false,
    input_schema: { type: "object", properties: { road_id: { type: "string" } } },
    output_schema: { type: "object", properties: { status: { type: "string" } } },
  },
  {
    tool_id: "check_balance",
    name: "Check Balance",
    description: "Consultation solde bancaire (mock)",
    agent_ids: ["banking-agent"],
    permissions: ["banking:read"],
    risk_level: "MEDIUM",
    confirmation_required: false,
    input_schema: { type: "object", properties: { account_id: { type: "string" } } },
    output_schema: { type: "object", properties: { balance: { type: "number" } } },
  },
  {
    tool_id: "control_device",
    name: "Control Device",
    description: "Contrôle un appareil domotique",
    agent_ids: ["home-agent"],
    permissions: ["home:control"],
    risk_level: "MEDIUM",
    confirmation_required: true,
    input_schema: {
      type: "object",
      properties: { device_id: { type: "string" }, action: { type: "string" } },
    },
    output_schema: { type: "object", properties: { success: { type: "boolean" } } },
  },
  {
    tool_id: "calculate_route",
    name: "Calculate Route",
    description: "Calcul d'itinéraire",
    agent_ids: ["location-agent", "mapping-agent"],
    permissions: ["location:read"],
    risk_level: "LOW",
    confirmation_required: false,
    input_schema: {
      type: "object",
      properties: { origin: { type: "string" }, destination: { type: "string" } },
    },
    output_schema: { type: "object", properties: { distance_km: { type: "number" } } },
  },
];

/** Enregistre tous les agents et tools dans le Core — sans modifier le Core */
export function registerAllAgents(core: TessCoreOrchestrator): void {
  for (const agent of ALL_AGENTS) {
    core.agentRegistry.register(agent);
  }
  for (const tool of DEFAULT_TOOLS) {
    core.toolRegistry.register(tool);
  }
}

export {
  orchestratorAgent,
  reasoningAgent,
  planningAgent,
  securityAgent,
  auditAgent,
  supervisorAgent,
  emergencyAgent,
  fireAgent,
  medicalAgent,
  trafficAgent,
  mappingAgent,
  locationAgent,
  universityAgent,
  commerceAgent,
  bankingAgent,
  homeAgent,
  communicationAgent,
  legalAgent,
};

export { createAgentStub } from "./base/create-agent-stub.js";
