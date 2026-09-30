import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../..", import.meta.url));
const json = async (path) => JSON.parse(await readFile(join(root, path), "utf8"));

test("all registries are present and non-empty", async () => {
  for (const path of [
    "agents/manifests/registry.json",
    "tools/registry.json",
    "workers/registry.json",
    "integrations/registry.json"
  ]) {
    const document = await json(path);
    const collection = Object.values(document).find(Array.isArray);
    assert.ok(collection?.length, `${path} should contain entries`);
  }
});

test("sensitive tools are explicit about side effects and confirmation", async () => {
  const registry = await json("tools/registry.json");
  const sensitive = registry.tools.filter((tool) => tool.risk_level === "HIGH" || tool.risk_level === "CRITICAL");
  assert.ok(sensitive.length > 0);
  for (const tool of sensitive) {
    assert.equal(typeof tool.side_effects, "boolean");
    assert.equal(typeof tool.confirmation_required, "boolean");
    assert.ok(tool.timeout_ms > 0);
  }
});

test("banking and ecommerce fixtures cannot claim real execution", async () => {
  for (const path of ["mocks/banking/scenarios.json", "mocks/ecommerce/scenarios.json"]) {
    const fixture = await json(path);
    assert.ok(["MOCK", "SANDBOX"].includes(fixture.mode));
    assert.match(fixture.warning, /no .*executed/);
  }
});

test("database migration includes idempotency and audit foundations", async () => {
  const migration = await readFile(join(root, "database/migrations/0001_initial.sql"), "utf8");
  assert.match(migration, /CREATE TABLE idempotency_keys/);
  assert.match(migration, /CREATE TABLE audit_logs/);
  assert.match(migration, /CREATE TABLE events/);
  assert.match(migration, /CREATE TABLE missions/);
});

test("public API contract is versioned", async () => {
  const openapi = await readFile(join(root, "packages/contracts/openapi/tess-v1.yaml"), "utf8");
  assert.match(openapi, /url: \/api\/v1/);
  assert.match(openapi, /version: 1\.0\.0/);
  assert.match(openapi, /apiKeyAuth:/);
  assert.match(openapi, /name: X-API-Key/);
});
