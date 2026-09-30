# TESS — modèle de données Phase 0

PostgreSQL est la source relationnelle de vérité. Redis est réservé au cache,
aux verrous, aux limites et à l'état temporaire ; il ne remplace pas
PostgreSQL. Les octets lourds vont dans Object Storage. La recherche vectorielle
reste spécialisée et ne devient pas la base métier.

## Tables initiales

La migration `0001_initial.sql` fournit les fondations de users,
organisations, missions, tâches, registries, événements, audit et idempotence.
La migration `0003_phase0_platform.sql` ajoute :

- `profiles`, `devices`, `sessions`, `consents` ;
- `permissions`, `policies`, `approvals` ;
- `agent_health`, `tool_calls`, `integration_requests` ;
- `outbox_events`, `dead_letter_jobs` ;
- `memory_partitions`.

Ce n'est volontairement pas un catalogue artificiel de plus de 100 tables.
Les domaines Geo, Legal, Commerce, Banking, Voice et City seront ajoutés par
migrations versionnées lorsque leurs contrats et responsables seront validés.

## Garanties

- IDs applicatifs opaques, non prédictibles.
- Contraintes SQL sur les états et les risques.
- Hash des tokens et des inputs ; jamais la valeur brute.
- Index sur corrélation, mission, ressource, outbox et DLQ.
- Migrations append-only avec rollback documenté.
- Aucun seed de credential bancaire ou de donnée sensible.

## Stratégie offline

Les clients utiliseront une outbox locale contenant un événement unique et une
clé d'idempotence. Le serveur répondra avec un accusé explicite. La résolution
des conflits dépendra du type de donnée : merge, server-wins, client-wins ou
revue humaine. Une seule stratégie globale est interdite.