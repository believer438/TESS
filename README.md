# T.E.S.S — Territorial Emergency, Security & Services System

Plateforme d'intelligence opérationnelle urbaine modulaire. TESS Core orchestre
des agents plug-and-play sans modification du cœur.

> **État actuel : socle exécutable et console TESS intégrée.** Le pipeline
> API → orchestrateur → agents → outils → policy → événements est opérationnel
> en mode local. Les intégrations externes, PostgreSQL/Redis et les providers
> LLM cloud restent explicitement optionnels et passent en mode dégradé ou
> sandbox lorsqu'ils ne sont pas configurés.

L'API peut valider des access tokens B-ID par introspection OIDC RFC 7662 lorsque
le client confidentiel T.E.S.S. et son audience sont configurés côté serveur.
Cette intégration n'est pas encore activée dans l'environnement déployé; voir
[`docs/DEVELOPMENT_GAPS.md`](docs/DEVELOPMENT_GAPS.md).

Le frontend officiel se trouve dans `D:/admin/MES PROJETS/TESS/tess_web_app`.
Il consomme l'API versionnée, le chat SSE et le flux SSE d'événements ; il ne
présente pas les données de ville, de tâches ou d'agents comme réelles lorsque
le backend ne les fournit pas.

## Architecture

```
TESS Core (orchestrateur central)
├── Agent Registry / Tool Registry
├── Policy Engine / Permission Engine
├── Mission System / Event Bus
├── Context Engine / Memory
├── API Gateway
└── Agents spécialisés (modules plug-and-play)
```

## Structure

```text
T.E.S.S/
├── core/              # TESS Core — NE PAS modifier pour ajouter agents
├── agents/            # Agents plug-and-play et manifests
├── apps/              # tess-mobile, tess-web, tess-control, tess-marketplace
├── connectors/        # Intégrations externes (MOCK/SANDBOX/PRODUCTION)
├── workflows/         # 7 scénarios YAML
├── ui/                # Design system liquid glass
├── attached_assets/   # Vision et specs TESS
├── docs/              # Documentation
└── tools/             # Validation structure
```

## Ajouter un agent en moins d'un jour

Pour ajouter un agent métier au runtime Python de production sans modifier le
bootstrap, créer un module Python déployé avec TESS qui expose
`create_tess_agents(event_bus=..., tool_registry=...)`. Le module peut d'abord
enregistrer ses tools avec `register_tess_tools(tool_registry)`. Chaque agent
doit déclarer une `AgentDefinition`; chacun de ses tools doit exister dans le
Tool Registry et autoriser explicitement son ID. Ajouter ensuite le nom du
module à `TESS_AGENT_PLUGIN_MODULES`, une allowlist JSON configurée côté serveur.
Pour les capacités externes asynchrones, le module peut aussi exposer
`register_tess_task_verifiers(task_reconciler)` afin que le bus réconcilie les
résultats signalés par l'adaptateur. Le bootstrap refuse les modules invalides
ou incomplets. Voir
[`docs/configuration.md`](docs/configuration.md#variables--plateforme-env).

Le contrat complet, les permissions et les règles de validation sont décrits
dans [`docs/configuration.md`](docs/configuration.md#variables--plateforme-env).
Les agents TypeScript de `agents/index.ts` ne sont pas automatiquement activés
dans le runtime Python/API.

## Références d'architecture et historique Phase 0

La spécification principale est `attached_assets/TESS_—_Master_Architecture,_Engineering_Specification_&_Build__1790185084964.pdf`.
Les décisions de cette phase sont documentées dans `docs/architecture/phase-0-system.md`,
`docs/security/phase-0-controls.md`, `docs/database/phase-0-data-model.md` et
`docs/adr/ADR-011-phase0-contract-first.md`.

Le premier socle fournit :

- contrats Pydantic et JSON Schema pour agents, tools, missions, tâches,
  événements, politiques, santé et audit ;
- migration SQL append-only `database/migrations/0003_phase0_platform.sql` ;
- limites API Gateway et AI Gateway en mode `CONTRACT_ONLY` ;
- runtime worker avec arrêt propre, sans prétendre traiter un job ;
- compose PostgreSQL + Redis + Gateway + AI Gateway + worker ;
- règles de développement dans `AGENTS.md` ;
- validations de structure, manifests et contrats.

Les documents Phase 0 restent la référence historique des contrats et des
garde-fous. La console frontend actuelle est une application séparée et
consomme désormais ces contrats versionnés.

### Démarrer les squelettes séparés

Depuis `artifacts/TESS` :

```bash
cp .env.example .env
# Remplacer CHANGE_ME_LOCAL_ONLY par une valeur locale non réutilisée en production.
docker compose -f infrastructure/docker/compose.phase0.yml up --build
```

Les ports de développement sont `8000` pour l'API Gateway et `8001` pour
l'AI Gateway. Les routes métier répondent volontairement `501` tant que TESS
Core, Policy Engine, Permission Engine, audit et tests de phase suivante ne
sont pas activés.

### Vérifier la phase 0

```bash
python -m compileall -q packages services workers
python tools/validate_agents.py
node tools/validate-architecture.mjs
node tests/contract/architecture.test.mjs
```

## Démarrage local recommandé

Terminal 1 — API :

```bash
cd "D:/admin/MES PROJETS/TESS/ia"
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — console TESS :

```bash
cd "D:/admin/MES PROJETS/TESS/tess_web_app"
npm install
npm run dev -- --host 127.0.0.1
```

Pour un usage local sans fournisseur LLM ou PostgreSQL, le mode heuristique et
la persistance mémoire sont signalés comme dégradés ; ils ne sont pas présentés
comme des intégrations de production.

### Évaluer des scénarios réels sans action externe

Le script suivant teste des salutations, les capacités, un signalement, la
finance et une urgence. Il n'utilise aucun secret et ne déclenche aucune action
externe :

```bash
python tools/evaluate_tess_runtime.py --base-url http://127.0.0.1:8000
```

## Registre métier canonique

Le bootstrap de production enregistre cinq agents métier :
`support-agent`, `city-agent`, `market-agent`, `bank-agent` et `call-agent`.
`CallAgent` orchestre les demandes d'appel avec confirmation et dépend d'un
opérateur télécom configuré. Le provider local reste indisponible. Les anciens
modules spécialisés restent présents comme compatibilité de migration, mais
ne sont plus activés par `bootstrap_tess`; ils ne constituent donc pas des
capacités runtime disponibles. Les actions passent par le Tools Registry et
ne sont considérées réussies qu'après un résultat vérifié du connecteur.

## Phase 1 — TESS Core

### Bootstrap unique

Point d'entrée : `bootstrap.py` → appelé au **lifespan** de `main.py` :

```
DB connect → ALL agents → tool registry → event bus → orchestrator → audit → policy → monitoring
```

### Démarrage API

```bash
cd T.E.S.S
pip install -r requirements.txt
# Optionnel dev : pip install -e ".[dev]"
uvicorn main:app --host 0.0.0.0 --port 8000
```

### Validation automatique

```bash
PYTHONPATH=. python tools/tess_ready_check.py
PYTHONPATH=. pytest tests/integration/test_tess_pipeline.py -q
```

---

## TESS Ready Checklist

| # | Critère | Commande / Fichier |
|---|---------|-------------------|
| 1 | Bootstrap unique branché | `bootstrap.py` + `main.py` lifespan |
| 2 | exactement 4 agents métier enregistrés | `tools/tess_ready_check.py` |
| 3 | Pipeline User→Orchestrator→Agents→Tools | `tests/integration/test_tess_pipeline.py` |
| 4 | WebSocket chat → orchestrateur réel | `GET /ws/chat` + test intégration |
| 5 | Missions persistées (ORM) | `core/mission/persistence.py` → `core.missions` |
| 6 | Auth dev bypass **désactivé** par défaut | `TESS_AUTH_DEV_BYPASS=false` |
| 7 | Rate limiting stub actif | `core/api/middleware/rate_limit.py` |
| 8 | CORS strict configurable | `TESS_CORS_ORIGINS`, `TESS_CORS_STRICT` |
| 9 | Validation Pydantic inputs | `core/api/schemas/` |
| 10 | Health all agents | `GET /api/v1/agents/health/summary` |
| 11 | Audit branché | PostgreSQL ou mémoire via `resolve_audit_backend` |
| 12 | Policy + Permission engines | `core/policy`, `core/security/permissions` |
| 13 | Scénario incendie E2E | test `test_fire_emergency_pipeline` |
| 14 | Login + chat E2E | test `test_login_and_chat` |
| 15 | Pas de secrets en code | `.env.example` uniquement |

### Variables d'environnement clés

```env
TESS_AUTH_DEV_BYPASS=false
TESS_AUTH_REQUIRED=true
TESS_CORS_STRICT=true
TESS_RATE_LIMIT_ENABLED=true
TESS_EXTERNAL_MODE=PRODUCTION
TESS_ALLOW_MOCK_CONNECTORS=false
```

---

## Phase 0 — Historique

- Core stub fonctionnel (orchestrator, registries, mission, policy, context, memory, events, API)
- Agents plug-and-play (Core + Urgence + domaines)
- Workflows YAML documentés
- UI liquid glass (chat sheet, missions, marketplace, control)
