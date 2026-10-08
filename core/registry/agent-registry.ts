import type { AgentStatus, RiskLevel } from "../types/index.js";

export interface AgentDefinition {
  id: string;
  name: string;
  version: string;
  domain: string;
  description: string;
  permissions: string[];
  tools: string[];
  scope: string[];
  priority_handling: string[];
  risk_level: RiskLevel;
  status: AgentStatus;
  has_mini_orchestrator: boolean;
  keywords: string[];
}

export interface AgentHandleInput {
  intent: string;
  context: Record<string, unknown>;
  mission_id: string;
}

export interface AgentHandleResult {
  agent_id: string;
  status: "ACCEPTED" | "REJECTED" | "FAILED";
  message: string;
  output: Record<string, unknown>;
}

export interface AgentPlugin {
  definition: AgentDefinition;
  handle(input: AgentHandleInput): Promise<AgentHandleResult>;
  health(): Promise<{ status: "healthy" | "degraded" | "unhealthy"; details: string }>;
}

export class InMemoryAgentRegistry {
  private readonly agents = new Map<string, AgentPlugin>();

  register(agent: AgentPlugin): void {
    if (this.agents.has(agent.definition.id)) {
      throw new Error(`Agent déjà enregistré: ${agent.definition.id}`);
    }
    this.agents.set(agent.definition.id, agent);
  }

  get(id: string): AgentPlugin | undefined { return this.agents.get(id); }

  list(): AgentDefinition[] { return Array.from(this.agents.values(), (a) => a.definition); }

  findByIds(agentIds: string[]): AgentPlugin[] {
    const requested = new Set(agentIds.map((id) => id.trim()).filter(Boolean));
    return Array.from(this.agents.values()).filter((agent) =>
      agent.definition.status === "ENABLED" &&
      requested.has(agent.definition.id)
    );
  }

  /** Compatibilité legacy : le texte ne sélectionne plus d’agent. */
  findByKeyword(_text: string): AgentPlugin[] { return []; }

  findByDomain(domain: string): AgentPlugin[] {
    return Array.from(this.agents.values()).filter((agent) =>
      agent.definition.status === "ENABLED" && agent.definition.domain === domain
    );
  }
}
