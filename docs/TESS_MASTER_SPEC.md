# TESS — spécification normative de Phase 0

Ce fichier est la référence locale normalisée pour le socle. Il synthétise les
deux documents fournis dans `attached_assets/`. Les documents sources restent
la référence historique ; toute contradiction non résolue est signalée dans
`docs/analysis/contradictions-and-dependencies.md`.

## Vision

TESS est une plateforme d'intelligence et d'orchestration multi-agents, pas un
chatbot monolithique. Elle doit pouvoir accueillir mobile, web, identité,
missions, agents spécialisés, tools, workers, connaissances, géographie,
communication et intégrations institutionnelles.

## Pipeline de confiance

`entrée utilisateur → compréhension → contexte → risque → capacités →
plan → politique → permission → approbation → exécution → vérification →
réponse → audit`.

Un modèle peut proposer et planifier. Il ne fait jamais autorité pour une
action critique.

## Architecture cible

```text
Apps mobile/web/admin/operator/mapper
        ↓
API Gateway / Realtime Gateway
        ↓
TESS Core + Identity
        ↓
Orchestrator + Policy Engine + Permission Engine + Risk Engine
        ↓
Agent Registry + Tool Registry + Integration Registry
        ↓
Event Bus / Queues → Workers
        ↓
PostgreSQL + Redis + Object Storage + Search/Geo/Vector
```

## Découpage Phase 0

- **Apps** : contrats de navigation et d'accès, aucune logique métier.
- **Services** : frontières et interfaces, cœur modulaire au départ.
- **Agents** : manifests, capacités, risques, outils et health.
- **Tools** : schémas, politiques d'appel et effets secondaires.
- **Workers** : jobs versionnés, retry, DLQ et idempotence.
- **Integrations** : adaptateurs et mocks explicites pour banque et e-commerce.
- **Packages** : contrats partagés, événements, auth abstraite, permissions,
  policies, logs et observabilité.
- **Database** : métadonnées de base et audit uniquement ; aucune donnée
  bancaire ou credential externe.

## Contrats transverses

Les identifiants de traçabilité obligatoires sont `request_id`, `correlation_id`,
`mission_id`, `task_id`, `event_id` et `tool_call_id` lorsque concernés.

Les événements sont versionnés. Les opérations critiques sont idempotentes.
Les sorties d'agents et d'intégrations doivent être vérifiées avant de changer
l'état d'une mission.

## États

Les missions utilisent un cycle détaillé :

`CREATED, CLASSIFIED, PLANNED, WAITING_APPROVAL, AUTHORIZED, RUNNING,
WAITING_EXTERNAL_SERVICE, WAITING_HUMAN, COMPLETED, FAILED, CANCELLED, EXPIRED`.

Les tâches et opérations externes utilisent les états génériques :

`PENDING, RUNNING, WAITING_APPROVAL, WAITING_EXTERNAL, SUCCESS, FAILED,
CANCELLED, UNKNOWN`.

La conversion entre ces deux niveaux est déterministe et documentée ; aucun
statut vague n'est accepté.

## Hors ligne

Le mobile possède un état local, une outbox, une inbox et un moteur de
synchronisation. Une opération mise en file sans accusé serveur reste
explicitement en attente.

## Intégrations

Banque et e-commerce restent autonomes. TESS utilise un service d'intégration,
un client d'API, une cartographie de permissions, une gestion d'erreurs et un
traitement de webhooks. Cette Phase 0 ne se connecte à aucun fournisseur réel.

## Règle d'arrêt

Cette phase s'arrête après validation du socle. La Phase 1 seulement pourra
implémenter TESS Core, après décision humaine sur les ADR et dépendances listés
dans le rapport.
