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
- Le binding est effacé lorsque le dossier quitte l’état d’attente d’approbation.

## Limites restantes

Cette étape empêche la confirmation d’une action différente, mais ne consomme
pas atomiquement le binding avant l’appel externe. Deux requêtes concurrentes
sur plusieurs instances pourraient donc tenter la même action. Une confirmation
à usage unique adossée à une transition PostgreSQL atomique et une idempotence
du connecteur restent nécessaires avant d’autoriser des appels réels. Les
connecteurs mock restent indisponibles et ne peuvent jamais produire un succès.

## Vérification

Les tests vérifient qu’un booléen sans binding est refusé, qu’un changement de
destination est refusé, et qu’une action inchangée confirmée atteint uniquement
le provider télécom (qui répond actuellement `UNAVAILABLE`).
