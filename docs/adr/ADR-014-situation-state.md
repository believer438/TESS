# ADR-014 — Situation State normalisé

## Décision

T.E.S.S. conserve `CaseRecord` comme source applicative du dossier et ajoute
`SituationState` comme projection factuelle persistante, reliée par
`case_id` et isolée par `user_id`.

L'état distingue les faits déclarés, les faits connus ou vérifiés, les
inconnues, les risques, les preuves, les actions en attente et la provenance.
Il ne donne aucun droit d'exécution au LLM et ne remplace ni la Policy ni le
registre des capacités.

## Raisons

- empêcher qu'une conversation successive écrase le contexte précédent ;
- exposer au Cognitive Engine un contrat stable et vérifiable ;
- conserver les affirmations utilisateur sans les présenter comme vérifiées ;
- permettre le suivi, l'audit et la réévaluation d'un dossier dans le temps.

## Persistance et sécurité

La table `core.situation_states` est créée par la migration Alembic 015,
indexée par utilisateur/session/statut et protégée par RLS. Le backend utilise
le `PostgresSituationStateStore` lorsque Supabase est disponible et un fichier
local explicite uniquement en mode dégradé.

## Invariants

1. Un état appartient à un seul utilisateur et à un seul dossier.
2. Une projection ne peut pas autoriser une action externe.
3. `CLAIMED` n'est jamais converti automatiquement en `VERIFIED`.
4. Toute information inconnue reste dans `unknowns` jusqu'à collecte ou
   vérification explicite.
