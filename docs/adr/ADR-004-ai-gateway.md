# ADR-004 — AI Gateway partagé

## Statut

Accepté pour l'abstraction commune. La stratégie de sélection et de repli du
provider est précisée et remplacée par [ADR-023](ADR-023-un-provider-llm.md).

## Contexte

Les agents ne doivent pas coder un fournisseur ou un modèle en dur.

## Décision

Tous les appels IA passent par une interface AI Gateway avec routage,
sorties structurées, limites, suivi de coût et observabilité. Aucun nom de
modèle ou secret de fournisseur n'est engagé dans un agent.

## Conséquences

Le provider et le modèle se configurent sans réécrire les agents. Le gateway
ne remplace pas les policies déterministes. La sélection d'un provider de
secours n'est pas impliquée par cette décision.
