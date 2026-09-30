# ADR-001 — Architecture backend hybride

## Contexte

La spécification exige des modules indépendants mais déconseille le
microservice prématuré.

## Problème

Un découpage process par dossier augmenterait les coûts et les pannes
distribuées ; un monolithe sans frontières empêcherait l'évolution.

## Options

1. microservices immédiats ;
2. monolithe global ;
3. modular monolith avec ports, contrats et extraction progressive.

## Décision

Choisir l'option 3. Core, identité, missions, policies, permissions, audit et
registries commencent dans un runtime modulaire ; les services externes ont
des frontières explicites.

## Conséquences

Les équipes peuvent travailler par domaine sans imposer un réseau local
complexe. Toute extraction ultérieure doit conserver les contrats.

## Alternatives rejetées

Microservices immédiats (sur-architecture) et monolithe non structuré
(couplage).
