# ADR-020 — Confirmation liée à l’action exacte

## Statut

Accepté — première étape du flux de confirmation du runtime.

## Contexte

Le booléen `confirmed` pouvait auparavant autoriser un tool sensible sans
preuve que l’utilisateur avait confirmé la même destination, le même motif et
les mêmes paramètres que ceux exécutés ensuite. La spécification UX exige que
la confirmation expire et soit liée à une opération précise.

## Décision

- `CanonicalAgent` calcule un SHA-256 canonique de l’utilisateur, de la session,
  de l’agent, du tool et de ses paramètres validés.
- La première tentative sensible retourne un aperçu de l’action et un binding
  expirant après dix minutes. Aucun tool n’est exécuté à cette étape.
- `OrchestratorService` conserve le binding dans `CaseRecord.collected.pending_action`,
  dans le dossier appartenant à l’utilisateur et à la session.
- Une confirmation ultérieure n’est acceptée que si le binding chargé par le
  serveur correspond exactement aux paramètres exécutés et n’a pas expiré.
  Un booléen client seul, un changement de paramètres ou une session différente
  laisse l’action en attente.
- `CaseService` consomme le binding une seule fois. PostgreSQL effectue un
  `UPDATE` conditionnel sur l’identifiant, le propriétaire, la session, le hash,
  l’expiration et l’absence d’une consommation antérieure. Le mode fichier
  local sérialise cette transition avec son verrou de processus.
- Le Tool Registry exige aussi le résultat d’une consommation serveur. Le
  champ `confirmed` de l’API d’invocation directe ne peut donc pas autoriser
  seul un tool sensible.
- Le binding est effacé lorsque le dossier quitte l’état d’attente d’approbation.

## Limites restantes

La consommation atomique empêche deux instances connectées au même PostgreSQL
de réutiliser le même binding. Le mode fichier ne protège que les requêtes du
même processus. Si le processus s’arrête après consommation, le résultat de
l’action est traité comme inconnu et la confirmation ne peut pas être rejouée.
Il reste à ajouter une clé d’idempotence comprise par l’opérateur télécom et un
parcours de réconciliation d’un résultat externe incertain avant d’autoriser
des appels réels. Les connecteurs mock restent indisponibles et ne peuvent
jamais produire un succès.

## Vérification

Les tests vérifient qu’un booléen sans binding est refusé, qu’un changement de
destination est refusé, que le binding local ne se consomme qu’une fois et que
la requête PostgreSQL est conditionnelle. Une action inchangée confirmée atteint
uniquement le provider télécom (qui répond actuellement `UNAVAILABLE`).
