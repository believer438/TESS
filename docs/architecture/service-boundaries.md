# Frontières de services

| Composant | Responsabilité Phase 0 | Dépendances autorisées |
|---|---|---|
| `api-gateway` | transport, versioning, correlation, validation d'entrée | contracts, auth |
| `core` | modèle de mission, task, event, audit metadata | contracts, policies, permissions |
| `identity` | interface d'identité, session et consentement | contracts, auth |
| `ai-gateway` | interface de routage de modèles, sans fournisseur imposé | contracts, observability |
| `voice` | frontière audio/STT/TTS/wake-word | contracts |
| `realtime` | sessions temps réel et handoff | contracts, events |
| `notifications` | façade des canaux de notification | contracts, workers |
| `media` | métadonnées et object storage abstrait | contracts |
| `geo` | contrats de recherche, position et vérification | contracts |
| `integrations` | façade résiliente vers adaptateurs externes | contracts, events |

La frontière ne signifie pas qu'un processus autonome doit être déployé
immédiatement. Le premier déploiement peut garder ces domaines dans un
modular monolith, avec ports/adapters et ownership séparé.
