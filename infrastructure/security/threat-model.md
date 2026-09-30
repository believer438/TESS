# Threat model initial

## Actifs

- identité et sessions ;
- contexte de mission ;
- permissions et consentements ;
- métadonnées d'intégration ;
- traces d'audit ;
- documents et localisations.

## Menaces prioritaires

- prompt injection depuis une source externe ;
- tool abuse et élévation de privilèges ;
- fuite de secret dans logs ou événements ;
- faux webhook ou rejeu ;
- double exécution d'un paiement/ordre ;
- accès inter-utilisateur (IDOR) ;
- agent indisponible présenté comme disponible ;
- faux succès après timeout ou panne réseau.

## Contrôles du socle

- schemas d'entrée et de sortie ;
- RBAC + ABAC et policy versionnée ;
- idempotency key ;
- correlation ID et audit ;
- mode MOCK/SANDBOX/PRODUCTION ;
- DLQ et retry borné ;
- health/readiness et résultat vérifié ;
- secrets uniquement hors dépôt.

## Limites

Ce document n'est pas un test de pénétration ni une certification de
conformité. Il devra être complété avec les flux réels et une revue humaine.
