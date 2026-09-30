# ADR-003 — Registres déclaratifs pour agents et tools

## Contexte

L'orchestrateur doit découvrir les capacités sans conditions hardcodées.

## Décision

Les agents, tools et workers sont enregistrés par manifests versionnés avec
capacités, permissions, risque, health, timeouts et owner. L'orchestrateur
consomme les interfaces et non les implémentations concrètes.

## Conséquences

Un nouvel agent peut être ajouté avec son manifest, ses tests et son
enregistrement sans réécrire le cœur.
