# ADR-022 — Dispatch de coordination sans rejeu aveugle

## Statut

Accepté — protection avant transport externe réel.

## Contexte

Un timeout de transport ne permet pas de savoir si un destinataire a reçu une
alerte. Le runtime appelait à nouveau le transport quand le même plan était
dispatché une seconde fois, et deux processus pouvaient charger simultanément
le même plan avant de l'envoyer.

## Décision

- L'état `DISPATCHING` est enregistré avant l'appel externe. Une seconde
  requête ne transmet rien si le plan est déjà réclamé ou si une transmission
  a déjà été confirmée.
- PostgreSQL réclame le dispatch par un `UPDATE` conditionnel sur les seuls
  états encore exécutables. Une seule instance peut gagner cette transition.
  En mode local sans store, un verrou par plan sérialise les appels du processus.
- Une réponse de transport sans référence de livraison ou une exception laisse
  l'état `OUTCOME_UNKNOWN` (ou `PARTIAL` si d'autres destinataires ont une
  livraison vérifiée). Ces états ne sont pas rejoués automatiquement.
- Les anciens plans `UNAVAILABLE` portant un événement `DISPATCH_FAILED` sont
  reclassés `OUTCOME_UNKNOWN`, car l'ancien code ne distinguait pas un rejet
  sûr d'un timeout après acceptation.
- Une tentative bloquée avant transport faute de connecteur reste `UNAVAILABLE`
  et invalide le jeton présenté; une nouvelle configuration exige une
  nouvelle confirmation. Aucun succès n'est inventé.
- Les routes de confirmation et de dispatch exigent `coordination:dispatch`
  (ou une permission administrative équivalente). Un jeton aléatoire à usage
  unique expire après dix minutes. Son hash et un hash canonique du message,
  du cas, des destinataires, canaux et adresses sont conservés côté serveur;
  le dispatch les consomme atomiquement dans PostgreSQL avant tout transport.
- Le jeton brut n'est retourné qu'une fois à la création de la confirmation.
  Les routes de lecture et les résultats de chat excluent les hashes et l'état
  interne de consommation.

## Conséquences

Un crash après la réclamation, y compris après l'acceptation externe, peut
laisser le plan en `DISPATCHING`. Il faut une réconciliation opérateur ou un
contrat fournisseur qui accepte une clé d'idempotence avant de reprendre. Cette
décision empêche un rejeu aveugle; elle ne garantit pas une livraison exactement
une fois côté fournisseur.

## Vérification

Les tests vérifient le non-rejeu d'une livraison réussie et d'un timeout
incertain, le rejet d'un jeton erroné, expiré ou lié à une action modifiée,
le masquage des hashes privés et la requête PostgreSQL de réclamation
conditionnelle.
