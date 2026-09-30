# Agent manifests

Manifests déclaratifs YAML — un fichier par agent dans ce dossier.

## Génération

```bash
cd T.E.S.S
PYTHONPATH=. python tools/generate_manifests.py
PYTHONPATH=. python tools/generate_manifests.py --dry-run
```

Le script :

1. Charge tous les agents via `bootstrap_all_agents()` + stack surveillance
2. Fusionne les champs depuis `agents/specs/<id>.yaml` si présent
3. Écrit `agents/manifests/<id>.yaml`
4. Met à jour `registry.json`

## Schéma manifest (spec §129–130)

| Champ | Description |
|-------|-------------|
| `id` | Identifiant unique (`kebab-case-agent`) |
| `name` | Nom affiché |
| `domain` | Domaine métier |
| `team` / `squad_id` | Squad organisationnelle |
| `permissions` | RBAC/ABAC |
| `tools` | Tools autorisés (Tool Registry) |
| `can` / `cannot` | Périmètre explicite |
| `dependencies` | Agents / composants requis |
| `workflows` | Workflows métier (YAML ou refs fichiers) |
| `risk_level` | LOW / MEDIUM / HIGH / CRITICAL |
| `health_endpoint` | URL health check |
| `execution_endpoint` | URL exécution |

## Fichiers

- `registry.json` — index de tous les manifests
- `<agent-id>.yaml` — manifest individuel (62 agents)

Avant activation production : tests, security review, staging deployment (spec §20).
