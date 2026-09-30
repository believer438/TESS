# T.E.S.S — règles pour les agents de développement

## 1. Périmètre

Ce fichier est la règle locale de travail pour tout agent qui modifie
`T.E.S.S/`. La spécification complète se trouve dans
`attached_assets/` et `docs/architecture.md`.

La priorité est :

`SAFETY > SECURITY > DATA INTEGRITY > CORRECTNESS > RELIABILITY > MAINTAINABILITY > PERFORMANCE`.

## 2. Comprendre avant de modifier

Avant toute modification importante :

1. lire ce fichier ;
2. lire le document d'architecture concerné ;
3. rechercher les consommateurs du contrat ;
4. vérifier les migrations, tests et manifests existants ;
5. proposer un ADR si la décision est structurante ;
6. modifier uniquement le domaine concerné ;
7. tester et documenter le changement.

Ne jamais créer une seconde version d'un contrat sans justification et période
de compatibilité.

## 3. Frontières obligatoires

Les couches restent séparées :

`UI → API/Gateway → Core → Orchestrator → Agent → Tool → Worker/Service → Integration → système externe`.

- un **agent** raisonne, classe, planifie ou coordonne ;
- un **tool** décrit une capacité appelée avec un schéma validé ;
- un **worker** exécute une tâche asynchrone ;
- un **service** fournit une capacité applicative durable ;
- une **integration** adapte un système externe.

Un agent ne lit jamais directement une base externe. Il passe par un tool puis
un service d'intégration.

## 4. Ajouter un agent plug-and-play

1. Créer `agents/<domaine>/<agent-id>/` avec manifest et stub ;
2. Implémenter `AgentPlugin` (voir `agents/types/agent-plugin.ts`) ;
3. Déclarer permissions, tools, scope et priority_handling ;
4. Enregistrer via `AgentRegistry.register()` — **sans modifier le Core** ;
5. Ajouter tests, documentation et workflow si applicable ;
6. Valider en staging avant activation.

## 5. Interdictions Phase 0

- pas de logique métier avancée durant la Phase 0 ;
- pas de fausse confirmation d'achat, paiement, appel, urgence ou contact ;
- pas d'accès direct d'un agent à une intégration ;
- pas de secrets dans le code ;
- pas de changement silencieux d'API.

## 6. Structure cible

```text
T.E.S.S/
├── core/           # TESS Core — stable, ne pas modifier pour ajouter agents
├── agents/         # Agents plug-and-play
├── apps/           # Applications (mobile, web, control, marketplace)
├── connectors/     # Intégrations externes
├── workflows/      # Scénarios YAML/JSON
├── ui/             # Design system partagé
└── docs/           # Documentation
```
