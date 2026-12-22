# ADR-018 — Cycle d'incident opérable et ingestion RAG indépendante

## Décision

Les dossiers restent la source de vérité opérationnelle. Le modèle propose une
intention et un niveau de risque, tandis que l'orchestrateur et les services
déterministes valident les permissions, l'idempotence et les résultats. Le
RAG extrait le texte avant le découpage, conserve les versions et la provenance,
et combine la pertinence vectorielle avec un recouvrement lexical borné.

Les sources sont des données : une instruction trouvée dans un document ne
peut pas autoriser une action. Les contenus HTML/JSON sont nettoyés ou
représentés comme texte ; un parseur PDF absent provoque une erreur explicite.

## Conséquences

- Un dossier peut être affecté, escaladé, accusé, résolu ou rouvert et chaque
  transition laisse un événement auditable.
- Une résolution conditionnelle doit être vérifiée explicitement.
- Les mutations d'affectation, d'escalade, d'accusé de réception, de résolution
  et de réouverture exigent un rôle opérateur; l'audit conserve l'identité de
  l'opérateur séparément du propriétaire citoyen du dossier.
- Les notifications dérivées d'événements sont uniques par utilisateur et
  événement source; le rejeu ne réinitialise pas leur état lu.
- Les connecteurs `MOCK` restent indisponibles pour toute affirmation d'action
  réelle.
- La file opérateur est protégée par le contrôle de rôle du backend.
