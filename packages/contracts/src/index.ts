export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type ExecutionStatus =
  | "PENDING"
  | "RUNNING"
  | "WAITING_APPROVAL"
  | "WAITING_EXTERNAL"
  | "SUCCESS"
  | "FAILED"
  | "CANCELLED"
  | "UNKNOWN";
export type IntegrationMode = "MOCK" | "SANDBOX" | "PRODUCTION";

export interface TraceContext {
  request_id: string;
  correlation_id: string;
  mission_id?: string;
  task_id?: string;
  event_id?: string;
  tool_call_id?: string;
}

export interface AgentManifest {
  agent_id: string;
  name: string;
  version: string;
  description: string;
  capabilities: string[];
  supported_domains: string[];
  permissions: string[];
  tools: string[];
  risk_level: RiskLevel;
  data_requirements: string[];
  human_escalation_rules: string[];
  health_endpoint: string;
  execution_endpoint: string;
  timeout_ms: number;
  owner: string;
  status: "PLANNED" | "ENABLED" | "DISABLED" | "MAINTENANCE";
}

export interface ToolManifest {
  tool_id: string;
  name: string;
  description: string;
  input_schema: string;
  output_schema: string;
  permissions: string[];
  risk_level: RiskLevel;
  side_effects: boolean;
  confirmation_required: boolean;
  authentication_required: boolean;
  timeout_ms: number;
  retry_policy: string;
  rate_limit: string;
}

export interface WorkerJob<TPayload = Record<string, unknown>> {
  job_id: string;
  job_type: string;
  version: number;
  queue: string;
  idempotency_key: string;
  trace: TraceContext;
  created_at: string;
  payload: TPayload;
}

export interface EventEnvelope<TPayload = Record<string, unknown>> {
  event_id: string;
  event_type: string;
  version: number;
  timestamp: string;
  producer: string;
  correlation_id: string;
  causation_id: string | null;
  payload: TPayload;
}

export interface IntegrationResult<TData = Record<string, unknown>> {
  integration_id: string;
  mode: IntegrationMode;
  status: ExecutionStatus;
  verified: boolean;
  external_reference?: string;
  data?: TData;
  error_code?: string;
  observed_at: string;
  trace: TraceContext;
}
