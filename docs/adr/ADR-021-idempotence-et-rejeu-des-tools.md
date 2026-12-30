# ADR-021 — Idempotence et rejeu des tools

## Statut

Accepté — garde-fou local avant intégration d'un registre de tâches durable.

## Contexte

Un timeout après l'envoi d'une action externe ne dit pas si le fournisseur l'a
exécutée. Rejouer automatiquement une action sans garantie d'idempotence peut
créer un second appel, signalement ou effet métier. Réutiliser la même clé avec
des paramètres différents ne doit pas renvoyer silencieusement le résultat de
la première demande.

## Décision

- `TaskRuntime` ne rejoue un tool que si son contrat déclare
  `idempotency_supported`. Les autres tools ont au plus une tentative par clé;
  un échec reste terminal dans ce runtime et ne déclenche pas de nouvel effet.
- Pour `POST /api/v1/tools/{tool_id}/invoke`, l'empreinte SHA-256 canonique
  lie la clé à l'utilisateur, à la session authentifiée, au tool, à l'agent et
  aux paramètres. Une même clé associée à une autre entrée renvoie HTTP 409.
- La route transmet au tool la session issue du contexte d'authentification
  serveur. Elle ne fait pas confiance à une session incluse dans les paramètres.
- Une entrée identique renvoie l'enregistrement existant. La clé fournie au
  connecteur est disponible dans le contexte d'exécution, mais cela ne prouve
  pas que le fournisseur externe l'honore.
- Les tâches directes restent stockées en mémoire dans le processus. Cette
  protection ne coordonne pas plusieurs processus et disparaît au redémarrage.
  Les actions externes réelles exigent un stockage durable et une clé
  reconnue par le fournisseur, ou une réconciliation métier avant nouvelle
  tentative.

## Conséquences

`idempotency_supported` est une déclaration de contrat, pas une preuve du
fournisseur. Ne l'activer pour une intégration externe qu'après vérification.
Les dossiers et actions critiques conservent leurs mécanismes persistants
propres.

## Vérification

Les tests couvrent l'absence de retry après échec incertain d'un tool non sûr,
le rejet d'une clé réutilisée avec une autre entrée et le contrat HTTP 409.
