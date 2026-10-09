import { readFile } from "node:fs/promises";
import { access } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const root = fileURLToPath(new URL("..", import.meta.url));
const requiredFiles = [
  "AGENTS.md",
  "README.md",
  "docs/TESS_MASTER_SPEC.md",
  "docs/analysis/contradictions-and-dependencies.md",
  "packages/contracts/src/index.ts",
  "packages/contracts/openapi/tess-v1.yaml",
  "database/migrations/0001_initial.sql",
  "database/migrations/0001_initial.down.sql",
  "mocks/banking/scenarios.json",
  "mocks/ecommerce/scenarios.json"
];

const registryRequirements = {
  "agents/manifests/registry.json": ["id", "domain", "team", "manifest"],
  "tools/registry.json": ["tool_id", "name", "input_schema", "output_schema", "permissions", "risk_level", "side_effects", "timeout_ms", "retry_policy", "rate_limit"],
  "workers/registry.json": ["worker_id", "name", "queue", "job_schema", "retry_policy", "dead_letter_queue", "visibility_timeout_ms", "idempotency", "health_endpoint", "status"],
  "integrations/registry.json": ["integration_id", "name", "mode", "adapter_path", "service_boundary", "status"]
};

async function readJson(relativePath) {
  return JSON.parse(await readFile(join(root, relativePath), "utf8"));
}

async function ensureFiles() {
  for (const relativePath of requiredFiles) {
    await access(join(root, relativePath));
  }
}

function ensureFields(items, fields, label) {
  if (!Array.isArray(items) || items.length === 0) {
    throw new Error(`${label} must contain at least one entry`);
  }
  for (const item of items) {
    for (const field of fields) {
      if (!(field in item)) {
        throw new Error(`${label} entry ${item.name ?? item.id ?? "unknown"} is missing ${field}`);
      }
    }
  }
}

async function ensureRegistries() {
  for (const [relativePath, fields] of Object.entries(registryRequirements)) {
    const registry = await readJson(relativePath);
    const collectionName = Object.keys(registry).find((key) => Array.isArray(registry[key]));
    ensureFields(registry[collectionName], fields, relativePath);
  }
}

async function ensureCanonicalBusinessAgents() {
  const registry = await readJson("agents/manifests/registry.json");
  const expected = ["support-agent", "city-agent", "market-agent", "bank-agent"];
  const ids = registry.agents?.map((agent) => agent.id) ?? [];
  if (ids.length !== expected.length || expected.some((id) => !ids.includes(id))) {
    throw new Error(`Canonical business agent registry must contain exactly: ${expected.join(", ")}`);
  }
}

async function ensureMockBoundaries() {
  for (const relativePath of ["mocks/banking/scenarios.json", "mocks/ecommerce/scenarios.json"]) {
    const fixture = await readJson(relativePath);
    if (!["MOCK", "SANDBOX"].includes(fixture.mode)) {
      throw new Error(`${relativePath} must explicitly use MOCK or SANDBOX`);
    }
    if (!fixture.warning || !fixture.warning.includes("no ")) {
      throw new Error(`${relativePath} must disclose that no real operation was executed`);
    }
    for (const scenario of fixture.scenarios) {
      if (scenario.verified !== true) {
        throw new Error(`${relativePath} scenarios require explicit fixture verification`);
      }
    }
  }
}

async function ensureRequiredDirectories() {
  for (const relativePath of ["apps", "services", "agents", "workers", "integrations", "packages", "infrastructure", "docs"]) {
    await access(join(root, relativePath));
  }
}

await ensureFiles();
await ensureRegistries();
await ensureCanonicalBusinessAgents();
await ensureMockBoundaries();
await ensureRequiredDirectories();
console.info("TESS architecture validation: OK");
