# ADR-002 — PostgreSQL comme source relationnelle

## Contexte

Le plan demande users, missions, tasks, permissions, policies, orders,
audit metadata et intégration metadata dans un stockage relationnel.

## Décision

Utiliser PostgreSQL pour la source de vérité relationnelle, avec migrations
versionnées. Redis sert uniquement au cache, aux locks, au rate limit et aux
queues complémentaires. Les gros médias vont dans un object storage abstrait.

## Conséquences

Le schéma initial reste volontairement limité aux métadonnées de plateforme.
PostGIS, recherche et vector search sont des capacités optionnelles derrière
des interfaces.
