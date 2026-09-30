import type { TessOrchestrator } from "../orchestrator/orchestrator.js";

export interface GatewayRequest {
  text: string;
  session_id: string;
  user_id: string;
  trace: { request_id: string; correlation_id: string };
}

export class TessApiGateway {
  constructor(private readonly orchestrator: TessOrchestrator) {}

  async handle(request: GatewayRequest) {
    return this.orchestrator.processMessage(request);
  }
}
