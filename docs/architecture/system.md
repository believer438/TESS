# Architecture système

## Flux nominal

```mermaid
flowchart LR
  U[Utilisateur] --> UI[Mobile / Web]
  UI --> GW[API Gateway]
  GW --> CORE[TESS Core]
  CORE --> ID[Identity]
  CORE --> ORCH[Orchestrator]
  ORCH --> POL[Policy + Permission + Risk]
  ORCH --> AR[Agent Registry]
  ORCH --> TR[Tool Registry]
  TR --> SVC[Services]
  SVC --> INT[Integration adapters]
  ORCH --> BUS[Versioned Event Bus]
  BUS --> W[Workers + DLQ]
  CORE --> DB[(PostgreSQL)]
  SVC --> CACHE[(Redis)]
  SVC --> OBJ[(Object Storage)]
  CORE --> OBS[Logs / Metrics / Traces / Audit]
```

## Principes d'isolation

- aucune app n'importe directement un agent ou une intégration ;
- aucun agent n'importe un client fournisseur externe ;
- les tools sont les seuls points d'appel contrôlés vers les services ;
- les workers consomment des jobs versionnés et sont idempotents ;
- les données sensibles sont séparées par domaine et scope ;
- une panne d'intégration ne doit pas rendre le Core indisponible.
