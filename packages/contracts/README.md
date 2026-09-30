# TESS Contracts

Source de vérité des interfaces inter-modules, API versionnées, messages
structurés et schémas d'intégrations.

- `openapi/tess-v1.yaml` décrit l'API publique réservée.
- `python/tess_contracts` porte les modèles Pydantic de transport.
- `schemas/` porte les JSON Schemas pour les manifests.

Les contrats ne contiennent pas de logique métier et interdisent les champs
qui ressemblent à des secrets dans les payloads de mission, d'événement et
d'audit.
