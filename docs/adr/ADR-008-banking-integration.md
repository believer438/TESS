# ADR-008 — Banque via intégration contrôlée

## Contexte

Les actions financières ont des effets irréversibles et aucun fournisseur
bancaire concret n'est défini.

## Décision

Utiliser `BankingIntegration` derrière un service et des tools. Phase 0 ne
contient que MOCK et SANDBOX contractuels. Tout paiement futur exigera policy,
confirmation, authentification déléguée, idempotence et vérification externe.

## Conséquences

TESS ne stocke pas de PIN ni de credential bancaire et ne prétend jamais qu'un
paiement est effectué sur la seule base d'une réponse d'agent.
