import type { TessCoreOrchestrator } from "../core/orchestrator/orchestrator.js";
import type { ToolDefinition } from "../core/types/index.js";
import { createAgentStub } from "./base/create-agent-stub.js";

/** Registre TypeScript historique; le bootstrap Python reste la source d'exécution. */
export const supportAgent = createAgentStub({
  id: "support-agent", name: "SupportAgent", domain: "support",
  description: "Assistance générale, orientation, dossiers et suivi.",
  permissions: ["support:read", "case:read", "case:create"],
  tools: ["case.create", "case.get", "follow_up.create"],
  keywords: ["aide", "dossier", "assistance", "suivi"],
});
export const cityAgent = createAgentStub({
  id: "city-agent", name: "CityAgent", domain: "city",
  description: "Ville, risques urbains, signalements et urgences.",
  permissions: ["geo:read", "incident:create", "emergency:report"],
  tools: ["search_place", "report_incident", "result_verification"],
  risk_level: "CRITICAL", keywords: ["ville", "danger", "urgence", "signalement"],
});
export const marketAgent = createAgentStub({
  id: "market-agent", name: "MarketAgent", domain: "commerce",
  description: "Commerce B-Market, produits, commandes et livraisons.",
  permissions: ["commerce:read", "commerce:cart", "commerce:order"],
  tools: ["search_products", "get_product", "add_to_cart", "payment_status"],
  keywords: ["produit", "commande", "livraison", "prix"],
});
export const bankAgent = createAgentStub({
  id: "bank-agent", name: "BankAgent", domain: "finance",
  description: "Consultations financières et opérations autorisées.",
  permissions: ["banking:read", "payment:request"],
  tools: ["get_balance", "payment_status", "result_verification"],
  risk_level: "CRITICAL", keywords: ["banque", "solde", "paiement", "transaction"],
});

export const ALL_AGENTS = [supportAgent, cityAgent, marketAgent, bankAgent];

const DEFAULT_TOOLS: ToolDefinition[] = [
  {tool_id: "search_place", name: "Search Place", description: "Recherche géographique vérifiée", agent_ids: ["city-agent"], permissions: ["geo:read"], risk_level: "LOW", confirmation_required: false, input_schema: {type: "object"}, output_schema: {type: "object"}},
  {tool_id: "search_products", name: "Search Products", description: "Recherche dans le catalogue B-Market", agent_ids: ["market-agent"], permissions: ["commerce:read"], risk_level: "LOW", confirmation_required: false, input_schema: {type: "object"}, output_schema: {type: "object"}},
  {tool_id: "get_balance", name: "Get Balance", description: "Consultation bancaire via intégration autorisée", agent_ids: ["bank-agent"], permissions: ["banking:read"], risk_level: "HIGH", confirmation_required: false, input_schema: {type: "object"}, output_schema: {type: "object"}},
  {tool_id: "case.create", name: "Create Case", description: "Crée un dossier persistant", agent_ids: ["support-agent", "city-agent", "market-agent", "bank-agent"], permissions: ["case:create"], risk_level: "MEDIUM", confirmation_required: false, input_schema: {type: "object"}, output_schema: {type: "object"}},
];

export function registerAllAgents(core: TessCoreOrchestrator): void {
  for (const agent of ALL_AGENTS) core.agentRegistry.register(agent);
  for (const tool of DEFAULT_TOOLS) core.toolRegistry.register(tool);
}

export { DEFAULT_TOOLS };
export { createAgentStub } from "./base/create-agent-stub.js";
