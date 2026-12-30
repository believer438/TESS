# ADR-018 — Agent d'appel canonique sous confirmation

## Statut

Accepté — cette décision précise et remplace le compte de quatre agents défini
par ADR-016. Les responsabilités existantes restent inchangées.

## Contexte

L'orchestration des appels fait partie du parcours principal demandé pour
T.E.S.S. Le dépôt possédait un `CallAgent` historique sous forme de stub, mais
aucun agent de production ne déclarait le tool `make_call`. Le binding du
connecteur télécom existait déjà, et son provider local refuse honnêtement
d'initier un appel lorsqu'aucun opérateur réel n'est configuré.

## Décision

- Ajouter `call-agent` au registre canonique comme agent spécialisé de
  communication.
- Lui attribuer uniquement le tool `make_call` et la permission
  `communication:call`.
- Exiger une destination, un motif et une confirmation serveur avant chaque
  appel de l'outil.
- La confirmation à l'étape actuelle est liée aux paramètres exacts et au
  dossier de session; son flux et ses limites de concurrence sont précisés par
  ADR-020.
- Conserver l'exécution derrière le Tool Registry et le connecteur télécom.
- Garder l'état `UNAVAILABLE` tant qu'un opérateur réel n'a pas retourné de
  résultat vérifiable.

## Conséquences

Le bootstrap expose cinq agents métier actifs. Le nouvel agent permet au Core
de router et de contrôler les demandes d'appel, mais ne rend pas l'opérateur
télécom opérationnel. Les secrets, la procédure de confirmation côté client,
les numéros ou références de destination approuvés et le contrat de l'opérateur
restent à configurer et tester avant tout appel réel.

## Vérification

Les tests de bootstrap vérifient l'agent, l'appartenance exclusive du tool,
son schéma, sa permission et le refus sans confirmation.
