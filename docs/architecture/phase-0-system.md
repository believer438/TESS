# TESS — architecture système Phase 0

## Décision d'architecture

TESS démarre avec un **modular monolith pour TESS Core** et des frontières
indépendantes pour les composants qui ont des contraintes de déploiement ou de
sécurité différentes :

- API Gateway ;
- Identity ;
- Core + orchestration ;
- Agent Platform ;
- AI Gateway ;
- Workers ;
- Notifications, Voice, Realtime, Media, Geo et Integrations.

La séparation est contractuelle avant d'être une multiplication de processus.
Un module ne gagne pas un accès de production uniquement parce qu'il existe dans
le monorepo.

## Flux normatif

```text
Client
  -> API Gateway
  -> Identity + TESS Core
  -> Context / Intent / Risk
  -> Capability + Agent Registry
  -> Plan
  -> Policy Engine
  -> Permission Engine
  -> Approval / Consent si nécessaire
  -> Tool Registry
  -> Worker / Service
  -> Integration
  -> Verification
  -> Mission + Event Bus + Audit
  -> réponse honnête au client
```

Le modèle IA n'est pas une autorité d'exécution. Il produit une proposition
structurée, soumise aux politiques, aux permissions, à l'approbation et à la
vérification.

## Frontières

| Composant | Responsabilité | Interdiction |
| --- | --- | --- |
| API Gateway | version API, correlation ID, limites, erreurs, headers | logique métier |
| Identity | sessions, OIDC, MFA, révocation, appareils | secrets bancaires |
| TESS Core | users, organisations, missions, tâches, événements | accès fournisseur direct |
| Orchestrator | capacités, sélection, plan, dépendances, reprise | contourner policy/permission |
| Agent | raisonnement spécialisé et planification | appeler une base externe |
| Tool | contrat d'action schématisé | exécuter sans autorisation |
| Worker | traitement asynchrone, retries, DLQ | annoncer un succès non confirmé |
| Integration | adaptateur externe et webhooks | exposer ses secrets au modèle |
| Audit | preuve append-only et corrélation | mots de passe, PIN, tokens bruts |

## Identifiants de traçabilité

Chaque mission critique doit conserver :

```text
request_id
  -> idempotency_key
  -> correlation_id
  -> mission_id
  -> task_id
  -> tool_call_id
  -> integration_request_id
  -> event_id
  -> audit_id
```

## Disponibilité et reprise

- Les agents `OFFLINE` et `DISABLED` sont exclus de la sélection.
- Les erreurs transitoires ont un retry borné.
- Les refus d'autorisation et erreurs de validation ne sont jamais retryés.
- Les jobs épuisés vont en DLQ, jamais en perte silencieuse.
- Une intégration sans confirmation externe laisse la mission en
  `WAITING_EXTERNAL_SERVICE` ou `FAILED`, jamais `COMPLETED`.
- Le handoff humain conserve uniquement le contexte explicitement autorisé.
- Les rappels et feedbacks d'apprentissage utilisent un store PostgreSQL
  branché au bootstrap quand la base est disponible ; sans base, le fallback
  mémoire reste explicitement limité à la Phase 0.
- La migration `005_reminders_learning` crée les index d'échéance et les
  politiques RLS ; une erreur du store durable ne doit pas être convertie en
  succès métier.

## Phase 0 et limites

Les routes de services présentes sont des frontières opérationnelles et des
contrats de santé. Elles ne déclenchent aucune action métier. Les modèles de
contrats sont prêts à être consommés par les implémentations de Phase 1.
