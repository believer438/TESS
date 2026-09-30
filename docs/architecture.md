# Architecture TESS

## Flux nominal

```text
Utilisateur → UI (mobile/web)
           → API Gateway (/api/v1/*)
           → TESS Core Orchestrator
           → Policy Engine
           → Agent Registry (routage)
           → Agents + Tools
           → Event Bus
           → Connectors (integrations externes)
```

## Composants Core (`core/`)

| Composant | Fichier | Rôle |
|-----------|---------|------|
| Orchestrator | `core/orchestrator/orchestrator.ts` | Route intents, crée missions |
| Agent Registry | `core/registry/agent-registry.ts` | Enregistrement dynamique agents |
| Tool Registry | `core/registry/tool-registry.ts` | Outils par agent |
| Mission System | `core/mission/mission-system.ts` | Missions P0–P4 |
| Policy Engine | `core/policy/policy-engine.ts` | Permissions, confirmations |
| Context Engine | `core/context/context-engine.ts` | Contexte user/screen/conversation |
| Memory Store | `core/memory/memory-store.ts` | Mémoire session/mission |
| Event Bus | `core/events/event-bus.ts` | Communication inter-agents |
| API Gateway | `core/api/gateway.ts` | Point d'entrée HTTP stub |

## Principe plug-and-play

Le Core expose `AgentPlugin` et `register()`. Les agents vivent dans `agents/` et s'enregistrent via `registerAllAgents()` sans toucher au code Core.

## Data Platform (`core/database/`)

Source unique des modèles ORM PostgreSQL — **9 schémas**, **38 tables** (dont OAuth) :

| Schéma | Module | Tables clés |
|--------|--------|-------------|
| `identity` | `core/database/models/identity/` | User, Profile, Session, Device, Consent, ConnectedAccount, OAuthClient, OAuthAuthorizationCode |
| `core` | `core/database/models/core/` | Conversation, Message, Mission, Task, Event |
| `security` | `core/database/models/security/` | Role, Permission, Policy, Approval |
| `organizations` | `core/database/models/organizations/` | Organization, Membership, OrganizationRole |
| `audit` | `core/database/models/audit/` | AuditLog |
| `geo`, `legal`, `commerce`, `devices` | idem | domaines métier |

**Connexion** : `DatabaseManager` async (`core/database/connection.py`) — instance globale `db_manager`, initialisée au lifespan FastAPI (`core/api/app.py`, `core/identity/__init__.py`).

**Services consommateurs** : Identity (`core/identity/services/`) importe les modèles via `core.database.models` ; les schémas Pydantic runtime (missions, audit in-memory) restent dans `core/mission/models.py` et `core/audit/models.py` — ce ne sont pas des duplicatas ORM.

**Migrations** : Alembic (`migrations/`) — révision `001_initial_schemas`.

## Références

- Spec master : `attached_assets/Pasted--TESS-MASTER-ARCHITECTURE-ENGINEERING-SPECIFICATION-BUI_1786616873917.txt`
- Règles agents : `agents.md`
