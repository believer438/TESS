/** Types partagés TESS Core — contrats stables */

export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export type MissionPriority = "P0" | "P1" | "P2" | "P3" | "P4";

export type MissionStatus =
  | "CREATED"
  | "PLANNING"
  | "RUNNING"
  | "WAITING_APPROVAL"
  | "WAITING_EXTERNAL"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED";

export type ExecutionStatus =
  | "PENDING"
  | "RUNNING"
  | "WAITING_APPROVAL"
  | "WAITING_EXTERNAL"
  | "SUCCESS"
  | "FAILED"
  | "CANCELLED"
  | "UNKNOWN";

export type AgentStatus = "PLANNED" | "ENABLED" | "DISABLED" | "MAINTENANCE";

export interface TraceContext {
  request_id: string;
  correlation_id: string;
  mission_id?: string;
  task_id?: string;
  event_id?: string;
  tool_call_id?: string;
}

export interface EventEnvelope<TPayload extends Record<string, unknown> = Record<string, unknown>> {
  event_id: string;
  event_type: string;
  version: number;
  timestamp: string;
  producer: string;
  correlation_id: string;
  causation_id: string | null;
  payload: TPayload;
}

export interface UserContext {
  user_id: string;
  session_id: string;
  locale: string;
  timezone: string;
  roles: string[];
  permissions: string[];
}

export interface ScreenContext {
  screen_id: string;
  active_panel?: string;
  visible_sheets: string[];
  metadata?: Record<string, unknown>;
}

export interface ConversationContext {
  conversation_id: string;
  message_count: number;
  last_intent?: string;
  active_mission_id?: string;
}

export interface TessContext {
  trace: TraceContext;
  user: UserContext;
  screen: ScreenContext;
  conversation: ConversationContext;
  metadata?: Record<string, unknown>;
}

export interface Intent {
  intent_id: string;
  raw_text: string;
  classified_domain: string;
  confidence: number;
  risk_level: RiskLevel;
  requires_confirmation: boolean;
  suggested_agents: string[];
}

export interface MissionTask {
  task_id: string;
  agent_id: string;
  tool_id?: string;
  status: ExecutionStatus;
  input?: Record<string, unknown>;
  output?: Record<string, unknown>;
  started_at?: string;
  completed_at?: string;
}

export interface Mission {
  mission_id: string;
  title: string;
  description: string;
  priority: MissionPriority;
  status: MissionStatus;
  intent_id: string;
  assigned_agents: string[];
  tasks: MissionTask[];
  created_at: string;
  updated_at: string;
  trace: TraceContext;
}

export interface PolicyDecision {
  allowed: boolean;
  requires_confirmation: boolean;
  requires_authentication: boolean;
  requires_human_escalation: boolean;
  reason: string;
  applied_policies: string[];
}

export interface ToolDefinition {
  tool_id: string;
  name: string;
  description: string;
  agent_ids: string[];
  permissions: string[];
  risk_level: RiskLevel;
  confirmation_required: boolean;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
}

export interface AgentRouteResult {
  agent_id: string;
  confidence: number;
  reason: string;
}

export interface OrchestratorResult {
  intent: Intent;
  mission: Mission | null;
  routed_agents: AgentRouteResult[];
  policy: PolicyDecision;
  events_emitted: string[];
}
