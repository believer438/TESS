# TESS — Roadmap phases 1 à 5

Roadmap extraite de la **TESS Master Architecture Specification** (`attached_assets/`, sections 102–107). Chaque phase produit un socle testable avant d'ajouter les domaines suivants.

---

## Phase 1 — TESS Core

**Objectif :** Avoir un cœur métier fonctionnel **indépendamment des domaines**.

### Livrables

| Module | Description |
|--------|-------------|
| Authentication | OAuth/OIDC, sessions, MFA, révocation |
| Users & Profiles | Identité, préférences, devices, consentements |
| Organizations | Hôpitaux, universités, entreprises, services publics |
| Conversations | Historique, contexte conversationnel |
| Missions & Tasks | Cycle de vie mission (CREATED → COMPLETED) |
| Events | Bus d'événements versionnés, correlation_id |
| Notifications | Push, email, SMS (via workers) |
| Permissions | RBAC + ABAC |
| Policies | Policy Engine — garde-fou actions sensibles |
| Audit | WHO/WHAT/WHEN/WHY pour actions critiques |
| Approvals | Confirmation utilisateur, handoff humain |

### Agents Core concernés

`reasoning-agent`, `planning-agent`, `context-agent`, `memory-agent`, `security-agent`, `audit-agent`

### Critère de fin

- Créer une mission, assigner des tâches, auditer une action sensible — **sans agent domaine**.
- Tests unitaires + intégration sur missions, permissions, policies.

### Priorité spec

**P0** — Identity, Core, Permissions, Audit

---

## Phase 2 — Agent Platform

**Objectif :** Plateforme d'agents extensible — ajouter un agent **sans réécrire l'orchestrateur**.

### Livrables

| Composant | Description |
|-----------|-------------|
| Agent Registry | Manifests YAML, health, capabilities |
| Tool Registry | Contrats tools, risk, confirmation |
| Capability Engine | Matching intent → agent par capacité |
| Agent health | ONLINE / DEGRADED / OFFLINE |
| Agent execution API | Endpoint standardisé par agent |
| Task scheduler | Dépendances, parallélisme, retries |
| Result verification | Ne jamais faire confiance au seul texte LLM |
| Failure recovery | Timeout, fallback, circuit breaker |
| Human escalation | Handoff opérateur avec contexte autorisé |

### Agents / outils

- Mini-orchestrateurs domaine (`*-orchestrator`)
- `tools/generate_manifests.py` — génération manifests
- Agent SDK (`agents/base/`) — logging, policy, health, events
- Stack surveillance : `surveillance-orchestrator`, monitors

### Critère de fin

- Enregistrer un agent mock, l'orchestrateur le découvre par capability.
- Test : agent OFFLINE → fallback ou escalade honnête.
- **62 manifests** générés et validés.

### Priorité spec

**P0** — Orchestrator, Agent/Tool Registry

---

## Phase 3 — AI Gateway

> Cette phase décrit une proposition historique. La règle active de déploiement
> est définie dans l'ADR-023 : un provider et un modèle cognitif sélectionnés,
> sans routage ni bascule automatique vers un autre modèle.

**Objectif :** Tous les agents passent par une passerelle IA partagée — **aucun nom de modèle codé en dur dans les agents**.

### Livrables

| Fonction | Description |
|----------|-------------|
| Model routing | Proposition historique; non actif dans le runtime standard |
| Prompt management | Templates versionnés |
| Structured outputs | Schémas validés |
| Retries & fallback | Proposition historique; indisponibilité explicite dans le runtime standard |
| Token / cost tracking | Dashboard coûts IA |
| Model observability | Latence, erreurs par modèle |
| Safety filters | Jailbreak, contenu sensible |
| RAG integration | Retrieval avec sources citées |

### Agents pilotes (via Gateway)

Conversation (à implémenter), `reasoning-agent`, agents juridiques RAG, geo knowledge

### Critère de fin

- Changer de modèle provider sans modifier le code des 62 agents.
- Tracer coût et latence par mission.

### Priorité spec

**P1** — AI Gateway

---

## Phase 4 — First Agents

**Objectif :** Valider l'orchestration multi-domaines **sans infrastructure institutionnelle lourde**.

### Agents prioritaires (spec §106)

| Agent | Domaine | Pourquoi |
|-------|---------|----------|
| ConversationAgent | core/communication | Dialogue, clarification, ton |
| NavigationAgent | ville | Itinéraires, ETA (via mobility/mapping) |
| CommunicationAgent | communication | SMS, voix, push |
| DocumentAgent | transverse | OCR, PDF, classification |
| EmergencyAgent | emergency | Workflows fire_incident, medical_emergency |

### État actuel TESS

| Agent spec | Statut repo |
|------------|-------------|
| EmergencyAgent | ✅ Implémenté + workflows |
| CommunicationAgent | ✅ Stub Phase 0 |
| NavigationAgent | ⚠️ Couvert par mobility-agent + mapping-agent |
| ConversationAgent | 📋 Spec dans `agents/specs/conversation-agent.yaml` |
| DocumentAgent | 📋 Spec dans `agents/specs/document-agent.yaml` |

### Scénarios de validation

1. **Incendie** — Emergency → Location → Fire → Communication → Audit
2. **Navigation** — « Emmène-moi là-bas » → Mapping → Mobility → Traffic
3. **Document** — Upload PDF → DocumentAgent → LegalAgent (si juridique)
4. **Appel supervisé** — CallAgent → Policy → Confirmation

### Critère de fin

- Tests multi-agents (spec §117) passent sur scénarios P0/P1.
- Mission replay disponible dans TESS Admin.

### Priorité spec

**P1** — Communication, Emergency, Mobile

---

## Phase 5 — GEO (Goma)

**Objectif :** Construire la **représentation géographique locale** — Goma comme premier dataset réel.

### Livrables (spec §107 + Geo Intelligence doc)

| Composant | Agent(s) |
|-----------|----------|
| Geo Knowledge | `local-knowledge-agent`, specs geo-knowledge |
| Place Registry | `mapping-agent`, alias locaux |
| Road Graph | `infrastructure-agent`, OSM sync |
| Geo Search | `local-knowledge-agent`, place-search (spec) |
| Local Names | `local-knowledge-agent`, local-name (spec) |
| Mapping App | TESS Mapper (app admin) |
| Geo Verification | geo-verification (spec) |
| Visual Geolocation | visual-geolocation (spec) |

### Phases Geo internes (attached_assets Geo doc)

1. Carte de base (routes, bâtiments, quartiers)
2. Geo Knowledge Graph
3. TESS Mapper (collecte terrain)
4. Visual Dataset
5. Visual Geolocation Engine
6. Fusion multimodale (photo + GPS + contexte)
7. Geo Confidence Engine
8. Connexion orchestrateur TESS

### Agents ville actuels

`ville-orchestrator`, `traffic-agent`, `mobility-agent`, `mapping-agent`, `local-knowledge-agent`, `infrastructure-agent`, `weather-agent`

### Critère de fin

- Recherche « Chez Maman X » via alias local avec score de confiance.
- Photo → candidats géolocalisés avec niveau de confiance (pas de promesse « 10 m² »).
- Observations terrain : PROPOSED → VERIFIED → PUBLISHED.

### Priorité spec

**P1** — Geo

---

## Synthèse timeline (12 mois — spec §153)

| Mois | Phase alignée | Focus |
|------|---------------|-------|
| 1 | Architecture | Repo, CI/CD, contrats, manifests |
| 2–3 | Phase 1 + 2 | Core, missions, orchestrateur, registry |
| 4 | Phase 3 + 4 | AI Gateway, premiers agents |
| 5 | Phase 5 | Geo Goma, navigation, trafic |
| 6+ | Phases 6–12 | Legal, Education, Banking, Voice, IoT, Hardening |

## Règle d'or

> **Ne pas coder toute la ville en un an.** Construire le socle qui permet d'ajouter un domaine en jours, pas en mois.

Voir aussi : [docs/team/README.md](team/README.md), [docs/agent_directory.md](agent_directory.md).
