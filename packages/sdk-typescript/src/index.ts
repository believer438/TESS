export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export interface ChatRequest {
  message: string;
  session_id?: string;
}

export interface ChatResponse {
  request_id: string;
  session_id: string;
  reply: string;
  intent_domain?: string | null;
  mission_id?: string | null;
  requires_confirmation: boolean;
  requires_user_input: boolean;
  data: Record<string, unknown>;
}

export interface ToolRegistrationRequest {
  tool_id: string;
  name: string;
  description?: string;
  agent_ids?: string[];
  permissions?: string[];
  risk_level?: RiskLevel;
  confirmation_required?: boolean;
  input_schema?: Record<string, unknown>;
  output_schema?: Record<string, unknown>;
}

export interface ToolDefinition extends Required<ToolRegistrationRequest> {}

export interface ToolInvokeRequest {
  params?: Record<string, unknown>;
  agent_id?: string;
  confirmed?: boolean;
}

export interface ToolInvokeResponse {
  tool_id: string;
  result: Record<string, unknown>;
}

export interface OAuthStartRequest {
  provider: string;
  redirect_uri: string;
  code_challenge: string;
  scopes?: string[];
}

export interface OAuthStartResponse {
  authorization_url: string;
  state: string;
  expires_in: number;
}

export interface TessClientOptions {
  baseUrl: string;
  accessToken?: string;
  apiKey?: string;
  fetch?: typeof globalThis.fetch;
}

export class TessApiError extends Error {
  readonly status: number;
  readonly requestId?: string;
  readonly details: unknown;

  constructor(status: number, message: string, details: unknown, requestId?: string) {
    super(message);
    this.name = "TessApiError";
    this.status = status;
    this.details = details;
    this.requestId = requestId;
  }
}

function requestId(): string {
  return `sdk_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
}

export class TessClient {
  readonly chat: { create: (body: ChatRequest) => Promise<ChatResponse> };
  readonly tools: {
    list: () => Promise<ToolDefinition[]>;
    register: (body: ToolRegistrationRequest) => Promise<ToolDefinition>;
    invoke: (toolId: string, body?: ToolInvokeRequest) => Promise<ToolInvokeResponse>;
  };
  readonly connections: {
    oauthStart: (serviceId: string, body: OAuthStartRequest) => Promise<OAuthStartResponse>;
  };

  private readonly baseUrl: string;
  private readonly accessToken?: string;
  private readonly apiKey?: string;
  private readonly fetchImpl: typeof globalThis.fetch;

  constructor(options: TessClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/$/, "");
    this.accessToken = options.accessToken;
    this.apiKey = options.apiKey;
    this.fetchImpl = options.fetch ?? globalThis.fetch;
    if (!this.fetchImpl) throw new Error("Fetch API indisponible");

    this.chat = { create: (body) => this.request<ChatResponse>("/chat", { method: "POST", body }) };
    this.tools = {
      list: () => this.request<ToolDefinition[]>("/tools"),
      register: (body) => this.request<ToolDefinition>("/tools/register", { method: "POST", body }),
      invoke: (toolId, body = {}) =>
        this.request<ToolInvokeResponse>(`/tools/${encodeURIComponent(toolId)}/invoke`, { method: "POST", body }),
    };
    this.connections = {
      oauthStart: (serviceId, body) =>
        this.request<OAuthStartResponse>(`/connect/${encodeURIComponent(serviceId)}/oauth/start`, { method: "POST", body }),
    };
  }

  private async request<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
    const headers: Record<string, string> = {
      Accept: "application/json",
      "X-Request-Id": requestId(),
    };
    if (init.body !== undefined) headers["Content-Type"] = "application/json";
    if (this.accessToken) headers.Authorization = `Bearer ${this.accessToken}`;
    if (this.apiKey) headers["X-API-Key"] = this.apiKey;
    const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
      method: init.method ?? "GET",
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
    const text = await response.text();
    const data: unknown = text ? JSON.parse(text) : undefined;
    if (!response.ok) {
      const record = data && typeof data === "object" ? data as Record<string, unknown> : undefined;
      throw new TessApiError(response.status, String(record?.detail ?? record?.message ?? "Erreur API TESS"), data, response.headers.get("X-Request-Id") ?? undefined);
    }
    return data as T;
  }
}
