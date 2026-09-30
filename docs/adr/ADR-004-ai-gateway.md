# ADR-004 — AI Gateway partagé

## Contexte

Les agents ne doivent pas coder un fournisseur ou un modèle en dur.

## Décision

Tous les appels IA passent par une interface AI Gateway avec routage,
sorties structurées, limites, suivi de coût et observabilité. Aucun nom de
modèle ou secret de fournisseur n'est engagé dans un agent.

## Conséquences

Le fournisseur, le modèle et le fallback peuvent changer sans réécrire les
agents. Le gateway ne remplace pas les policies déterministes.
