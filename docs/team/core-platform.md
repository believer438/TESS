# Squad Core / Platform

**Squad ID :** `SQUAD_CORE`  
**Mission :** Fournir le cerveau transversal — raisonnement, planification, contexte, sécurité, audit.

## Agents

| Agent | Rôle |
|-------|------|
| `reasoning-agent` | Inférence, analyse sémantique |
| `planning-agent` | Décomposition en tâches, DAG |
| `context-agent` | Contexte utilisateur / mission / écran |
| `memory-agent` | Mémoires séparées (user, mission, org) |
| `security-agent` | Risk assessment, blocages |
| `audit-agent` | Traçabilité WHO/WHAT/WHEN |
| `detail-agent` | Enrichissement specs agents |

## Reporting

```text
TESS Orchestrator
    └── Squad Core (platform layer)
            ├── reasoning + planning (pipeline intent)
            ├── context + memory (données autorisées)
            └── security + audit (garde-fous)
```

## Dépendances aval

Tous les agents domaine dépendent conceptuellement de `policy-engine`, `permission-engine`, `audit-agent`.
