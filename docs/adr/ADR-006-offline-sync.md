# ADR-006 — Synchronisation offline-first explicite

## Contexte

La connectivité locale peut être intermittente et une fausse confirmation est
dangereuse.

## Décision

Préparer local state, outbox, inbox, synchronisation et accusé serveur.
Chaque opération possède un identifiant idempotent et une stratégie de conflit
par domaine.

## Conséquences

L'UI devra distinguer demande locale, opération distante confirmée et échec.
Les opérations critiques ne sont jamais résolues automatiquement hors ligne.
