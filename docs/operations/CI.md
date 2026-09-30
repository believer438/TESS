# CI T.E.S.S.

Les workflows sous `infrastructure/ci-cd/` ciblent la racine actuelle du dépôt.
Ils ne supposent ni dossier imbriqué `T.E.S.S/`, ni fournisseur réel.

Les contrôles obligatoires sont :

1. compilation Python ;
2. suite `pytest` ;
3. typecheck TypeScript ;
4. validation architecture et structure ;
5. tests de contrats OpenAPI/registries ;
6. certification d'un Tool Manifest d'exemple.

Une CI verte prouve la cohérence du socle, pas la disponibilité d'un service
externe. Les tests MOCK/SANDBOX restent déterministes et aucune clé secrète ne
doit être injectée dans les workflows.
