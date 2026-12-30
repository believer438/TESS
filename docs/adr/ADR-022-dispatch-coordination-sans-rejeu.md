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
  et peut être reprise après configuration. Aucun succès n'est inventé.
- La route HTTP de dispatch exige `coordination:dispatch` (ou une permission
  administrative équivalente). Le booléen `confirmed` n'est pas encore une
  confirmation serveur à usage unique liée au destinataire et au contenu.

## Conséquences

Un crash après la réclamation, y compris après l'acceptation externe, peut
laisser le plan en `DISPATCHING`. Il faut une réconciliation opérateur ou un
contrat fournisseur qui accepte une clé d'idempotence avant de reprendre.
Avant d'activer un transport, il faut aussi remplacer le booléen de confirmation
par une confirmation serveur à usage unique liée au plan exact. Cette décision
empêche un rejeu aveugle; elle ne garantit pas une livraison exactement une
fois côté fournisseur.

## Vérification

Les tests vérifient le non-rejeu d'une livraison réussie et d'un timeout
incertain, ainsi que la requête PostgreSQL de réclamation conditionnelle.
