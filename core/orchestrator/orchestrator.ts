import type { AgentPlugin } from "../registry/agent-registry.js";
import { InMemoryAgentRegistry } from "../registry/agent-registry.js";
import { InMemoryToolRegistry } from "../registry/tool-registry.js";
import { InMemoryMissionSystem, riskToPriority } from "../mission/mission-system.js";
import { DefaultPolicyEngine } from "../policy/policy-engine.js";
import { InMemoryContextEngine } from "../context/context-engine.js";
import { InMemoryMemoryStore } from "../memory/memory-store.js";
import { InMemoryEventBus, createEventEnvelope } from "../events/event-bus.js";
import type {
  Intent,
  OrchestratorResult,
  RiskLevel,
  TessContext,
  TraceContext,
} from "../types/index.js";

export interface ProcessMessageInput {
  text: string;
  session_id: string;
  user_id: string;
  trace: TraceContext;
}

export interface TessOrchestrator {
  processMessage(input: ProcessMessageInput): Promise<OrchestratorResult>;
  getContext(sessionId: string): TessContext | undefined;
}

let intentCounter = 0;

function generateIntentId(): string {
  intentCounter += 1;
  return `int_${Date.now()}_${intentCounter}`;
}

function classifyRisk(text: string): RiskLevel {
  const lower = text.toLowerCase();
  const critical = ["incendie", "fire", "urgence", "emergency", "accident grave", "mort"];
  const high = ["ambulance", "hôpital", "hospital", "agression", "vol armé"];
  const medium = ["trafic", "traffic", "retard", "panne"];

  if (critical.some((k) => lower.includes(k))) return "CRITICAL";
  if (high.some((k) => lower.includes(k))) return "HIGH";
  if (medium.some((k) => lower.includes(k))) return "MEDIUM";
  return "LOW";
}

function classifyDomain(text: string, agents: AgentPlugin[]): string {
  const matches = agents.filter((a) => {
    const keywords = a.definition.keywords ?? [];
    return keywords.some((kw) => text.toLowerCase().includes(kw.toLowerCase()));
  });
  if (matches.length > 0) return matches[0].definition.domain;
  return "general";
}

/** Orchestrateur central TESS — route intents vers agents et gère missions */
export class TessCoreOrchestrator implements TessOrchestrator {
  readonly agentRegistry: InMemoryAgentRegistry;
  readonly toolRegistry: InMemoryToolRegistry;
  readonly missionSystem: InMemoryMissionSystem;
  readonly policyEngine: DefaultPolicyEngine;
  readonly contextEngine: InMemoryContextEngine;
  readonly memoryStore: InMemoryMemoryStore;
  readonly eventBus: InMemoryEventBus;

  constructor(
    agentRegistry: InMemoryAgentRegistry,
    toolRegistry: InMemoryToolRegistry,
    missionSystem: InMemoryMissionSystem,
    policyEngine: DefaultPolicyEngine,
    contextEngine: InMemoryContextEngine,
    memoryStore: InMemoryMemoryStore,
    eventBus: InMemoryEventBus
  ) {
    this.agentRegistry = agentRegistry;
    this.toolRegistry = toolRegistry;
    this.missionSystem = missionSystem;
    this.policyEngine = policyEngine;
    this.contextEngine = contextEngine;
    this.memoryStore = memoryStore;
    this.eventBus = eventBus;
  }

  getContext(sessionId: string): TessContext | undefined {
    return this.contextEngine.get(sessionId);
  }

  async processMessage(input: ProcessMessageInput): Promise<OrchestratorResult> {
    let context = this.contextEngine.get(input.session_id);
    if (!context) {
      context = this.contextEngine.createDefault(
        input.session_id,
        input.user_id,
        input.trace
      );
    }

    const enabledAgents = Array.from(
      new Map(
        this.agentRegistry
          .list()
          .filter((d) => d.status === "ENABLED")
          .map((d) => [d.id, this.agentRegistry.get(d.id)!])
      ).values()
    );

    const risk = classifyRisk(input.text);
    const domain = classifyDomain(input.text, enabledAgents);
    const keywordMatches = this.agentRegistry.findByKeyword(input.text);
    const domainMatches = this.agentRegistry.findByDomain(domain);

    const routedSet = new Map<string, AgentPlugin>();
    for (const agent of [...keywordMatches, ...domainMatches]) {
      routedSet.set(agent.definition.id, agent);
    }
    if (routedSet.size === 0) {
      const supervisor = this.agentRegistry.get("supervisor-agent");
      if (supervisor) routedSet.set(supervisor.definition.id, supervisor);
    }

    const routedAgents = Array.from(routedSet.values()).map((agent, idx) => ({
      agent_id: agent.definition.id,
      confidence: idx === 0 ? 0.9 : 0.6,
      reason: `Routé vers ${agent.definition.name} (domaine: ${agent.definition.domain})`,
    }));

    const intent: Intent = {
      intent_id: generateIntentId(),
      raw_text: input.text,
      classified_domain: domain,
      confidence: routedAgents.length > 0 ? 0.85 : 0.5,
      risk_level: risk,
      requires_confirmation: risk === "CRITICAL" || risk === "HIGH",
      suggested_agents: routedAgents.map((r) => r.agent_id),
    };

    const policy = this.policyEngine.evaluate({
      action: `process:${domain}`,
      agent_id: routedAgents[0]?.agent_id ?? "unknown",
      user_permissions: context.user.permissions,
      risk_level: risk,
      domain,
    });

    const mission = this.missionSystem.create({
      title: `Mission ${domain}`,
      description: input.text,
      priority: riskToPriority(risk),
      intent_id: intent.intent_id,
      assigned_agents: routedAgents.map((r) => r.agent_id),
      trace: input.trace,
    });

    this.missionSystem.updateStatus(mission.mission_id, "RUNNING");

    const eventsEmitted: string[] = [];

    const intentEvent = createEventEnvelope(
      "intent.classified",
      "tess-orchestrator",
      input.trace.correlation_id,
      { intent, mission_id: mission.mission_id },
      null
    );
    await this.eventBus.publish(intentEvent);
    eventsEmitted.push(intentEvent.event_id);

    for (const route of routedAgents) {
      const agent = this.agentRegistry.get(route.agent_id);
      if (!agent) continue;

      const result = await agent.handle({
        intent: input.text,
        context: { session_id: input.session_id, domain, risk },
        mission_id: mission.mission_id,
      });

      this.missionSystem.addTask(mission.mission_id, {
        agent_id: route.agent_id,
        status: result.status === "ACCEPTED" ? "RUNNING" : "PENDING",
        input: { intent: input.text },
        output: result.output,
        started_at: new Date().toISOString(),
      });

      const agentEvent = createEventEnvelope(
        "agent.handled",
        route.agent_id,
        input.trace.correlation_id,
        { result, mission_id: mission.mission_id },
        intentEvent.event_id
      );
      await this.eventBus.publish(agentEvent);
      eventsEmitted.push(agentEvent.event_id);
    }

    this.contextEngine.updateConversation(input.session_id, {
      message_count: context.conversation.message_count + 1,
      last_intent: domain,
      active_mission_id: mission.mission_id,
    });

    this.memoryStore.set({
      key: "last_intent",
      value: intent,
      scope: "session",
      scope_id: input.session_id,
    });

    return {
      intent,
      mission,
      routed_agents: routedAgents,
      policy,
      events_emitted: eventsEmitted,
    };
  }
}

/** Factory — assemble le Core TESS avec dépendances par défaut */
export function createTessCore(): TessCoreOrchestrator {
  return new TessCoreOrchestrator(
    new InMemoryAgentRegistry(),
    new InMemoryToolRegistry(),
    new InMemoryMissionSystem(),
    new DefaultPolicyEngine(),
    new InMemoryContextEngine(),
    new InMemoryMemoryStore(),
    new InMemoryEventBus()
  );
}
