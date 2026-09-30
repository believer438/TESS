import type { RiskLevel, ToolDefinition } from "../types/index.js";

export class InMemoryToolRegistry {
  private readonly tools = new Map<string, ToolDefinition>();

  register(tool: ToolDefinition): void {
    if (this.tools.has(tool.tool_id)) throw new Error(`Tool déjà enregistré: ${tool.tool_id}`);
    this.tools.set(tool.tool_id, tool);
  }

  get(toolId: string): ToolDefinition | undefined { return this.tools.get(toolId); }
  list(): ToolDefinition[] { return Array.from(this.tools.values()); }
}

export type RegisteredRisk = RiskLevel;
