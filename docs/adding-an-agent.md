# Guide — Ajouter un nouvel agent

## Prérequis

Lire `agents.md` et `docs/architecture.md`.

## Étapes (< 1 jour)

### 1. Créer le stub agent

```typescript
// agents/agriculture/index.ts
import { createAgentStub } from "../base/create-agent-stub.js";

export const agricultureAgent = createAgentStub({
  id: "agriculture-agent",
  name: "Agriculture Agent",
  domain: "agriculture",
  description: "Suivi cultures et marchés agricoles locaux.",
  permissions: ["agriculture:read"],
  tools: ["crop_status", "market_prices"],
  keywords: ["agriculture", "récolte", "ferme", "culture"],
  risk_level: "LOW",
});
```

### 2. Enregistrer dans le registre

Dans `agents/index.ts` :

```typescript
import { agricultureAgent } from "./agriculture/index.js";

export const ALL_AGENTS = [
  // ... agents existants
  agricultureAgent,
];
```

### 3. Ajouter des tools (optionnel)

Dans `DEFAULT_TOOLS` de `agents/index.ts` ou via `core.toolRegistry.register()` au bootstrap.

### 4. Workflow (optionnel)

Créer `workflows/agriculture_query.yaml` avec triggers, agents et steps.

### 5. UI marketplace (optionnel)

Ajouter une entrée dans `DEMO_SKILLS` de l'app mobile ou web.

## Ce qu'il ne faut PAS faire

- Modifier `core/orchestrator/` pour un agent spécifique
- Accéder directement à une intégration externe depuis l'agent
- Ajouter de secrets ou credentials

## Validation

```bash
pnpm run validate
pnpm run typecheck
```
