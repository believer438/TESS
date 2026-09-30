# Structure du repository

```text
T.E.S.S/
├── apps/                 # mobile, web, admin, operator, mapper
├── services/             # gateway, core, identity, AI, voice, realtime, etc.
├── agents/               # manifests, registre et frontières d'agents
├── tools/                # registre des tools schema-first
├── workers/              # jobs asynchrones, retries et DLQ
├── integrations/         # adaptateurs externes isolés
├── mocks/                # fixtures MOCK/SANDBOX explicites
├── packages/             # contrats et mécanismes transverses
├── database/migrations/   # schéma versionné et rollback
├── infrastructure/       # Docker, Kubernetes, CI/CD, monitoring, security
├── tests/                # checks structurels et contrats
└── docs/                 # architecture, ADR, sécurité et validation
```

## Règle d'ownership

Un domaine possède son code, ses tests, ses manifests, ses docs et ses
contrats. Il ne modifie pas un autre domaine pour contourner un contrat. Les
changements transverses passent par `packages/contracts`, une migration ou un
événement versionné.

## Indépendance pratique

L'indépendance de Phase 0 signifie :

- aucune dépendance circulaire entre domaines ;
- appels externes derrière interfaces ;
- mocks déterministes ;
- configuration par environnement ;
- health/readiness par runtime ;
- tests exécutables sans fournisseur réel.

Elle ne signifie pas que chaque dossier est déjà un microservice déployé.
