import { existsSync } from "node:fs";
import { join } from "node:path";

const root = join(import.meta.dirname, "..");

const requiredDirs = [
  "core",
  "core/orchestrator",
  "core/registry",
  "core/mission",
  "core/policy",
  "core/context",
  "core/memory",
  "core/events",
  "core/api",
  "agents",
  "apps",
  "connectors",
  "workflows",
  "ui",
  "docs",
  "attached_assets",
];

const requiredFiles = [
  "agents.md",
  "README.md",
  "core/index.ts",
  "agents/index.ts",
  "ui/index.ts",
  "workflows/fire_incident.yaml",
];

let errors = 0;

for (const dir of requiredDirs) {
  const path = join(root, dir);
  if (!existsSync(path)) {
    console.error(`MISSING DIR: ${dir}`);
    errors++;
  }
}

for (const file of requiredFiles) {
  const path = join(root, file);
  if (!existsSync(path)) {
    console.error(`MISSING FILE: ${file}`);
    errors++;
  }
}

if (errors > 0) {
  console.error(`\nValidation failed: ${errors} issue(s)`);
  process.exit(1);
}

console.log("TESS structure validation: OK");
