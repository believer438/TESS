import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const filesToScan = [
  "README.md",
  "AGENTS.md",
  ".env.example",
  ".env.identity.example",
  ".env.database.example",
  ".env.ai.example",
  ".env.connectors.example",
  ".env.security.example",
  ".env.mobile.example",
  "packages/contracts/src/index.ts",
  "agents/registry.json",
  "tools/registry.json",
  "workers/registry.json",
  "integrations/registry.json",
  "mocks/banking/scenarios.json",
  "mocks/ecommerce/scenarios.json"
];
const forbidden = [
  /API_KEY\s*=\s*["'][^$<{]/i,
  /PRIVATE_KEY\s*=\s*["'][^$<{]/i,
  /PASSWORD\s*=\s*["'][^$<{]/i,
  /-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----/i
];

for (const relativePath of filesToScan) {
  const content = await readFile(join(root, relativePath), "utf8");
  for (const pattern of forbidden) {
    if (pattern.test(content) && relativePath !== ".env.example") {
      throw new Error(`Possible secret pattern in ${relativePath}: ${pattern}`);
    }
  }
}

const envExample = await readFile(join(root, ".env.example"), "utf8");
if (!envExample.includes("TESS_EXTERNAL_MODE=MOCK")) {
  throw new Error(".env.example must default external integrations to MOCK");
}
console.info("TESS architecture lint: OK");
