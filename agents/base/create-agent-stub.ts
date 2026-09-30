import type {
  AgentDefinition,
  AgentHandleInput,
  AgentHandleResult,
  AgentPlugin,
} from "../../core/registry/agent-registry.js";

export type { AgentDefinition, AgentPlugin, AgentHandleInput, AgentHandleResult };

export interface CreateAgentStubOptions {
  id: string;
  name: string;
  domain: string;
  description: string;
  permissions?: string[];
  tools?: string[];
  scope?: string[];
  priority_handling?: AgentDefinition["priority_handling"];
  risk_level?: AgentDefinition["risk_level"];
  has_mini_orchestrator?: boolean;
  keywords?: string[];
  acceptMessage?: string;
}

/** Factory pour créer un agent stub plug-and-play */
export function createAgentStub(options: CreateAgentStubOptions): AgentPlugin {
  const definition: AgentDefinition = {
    id: options.id,
    name: options.name,
    version: "0.1.0",
    domain: options.domain,
    description: options.description,
    permissions: options.permissions ?? [`${options.domain}:read`],
    tools: options.tools ?? [],
    scope: options.scope ?? [options.domain],
    priority_handling: options.priority_handling ?? ["P0", "P1", "P2", "P3", "P4"],
    risk_level: options.risk_level ?? "LOW",
    status: "ENABLED",
    has_mini_orchestrator: options.has_mini_orchestrator ?? false,
    keywords: options.keywords ?? [],
  };

  return {
    definition,
    async handle(input: AgentHandleInput): Promise<AgentHandleResult> {
      return {
        agent_id: definition.id,
        status: "ACCEPTED",
        message:
          options.acceptMessage ??
          `${definition.name} a reçu la demande et prépare une réponse.`,
        output: {
          domain: definition.domain,
          mission_id: input.mission_id,
          stub: true,
        },
      };
    },
    async health() {
      return { status: "healthy" as const, details: `${definition.name} operational` };
    },
  };
}
