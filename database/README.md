# Database

PostgreSQL est la source relationnelle de vérité. Les migrations sont
append-only et testées avant staging. Cette Phase 0 ne crée que les
métadonnées de plateforme ; aucune credential bancaire ou donnée métier
sensible n'est seedée.
