# TESS — contrôles de sécurité Phase 0

## Modèle de menace initial

Les menaces prioritaires sont :

1. prompt injection depuis un document, une page ou une intégration ;
2. élévation de privilège entre utilisateur, agent, tool et organisation ;
3. IDOR sur mission, mémoire, document ou intégration ;
4. fuite de secrets dans logs, événements, traces ou erreurs ;
5. double exécution d'une action critique après timeout ou reconnexion ;
6. fausse confirmation d'un fournisseur indisponible ;
7. agent ou worker compromis appelant une intégration hors scope ;
8. réintroduction d'une donnée offline obsolète ou privée dans une donnée publique.

## Contrôles obligatoires

- **Zero Trust** : chaque requête porte identité, scope, organisation, purpose,
  corrélation et durée.
- **RBAC + ABAC** : un rôle seul ne suffit jamais pour une donnée sensible.
- **Fail closed** : absence de policy, permission, consentement ou confirmation
  bloque l'action.
- **Data minimization** : le contexte fourni à un agent est une projection
  minimale et non l'objet utilisateur complet.
- **Secret isolation** : les secrets sont résolus par l'intégration depuis
  l'environnement/KMS ; le LLM ne reçoit jamais la valeur.
- **Anti-rejeu** : `idempotency_key` unique par action critique et hash des
  entrées persisté.
- **Validation** : JSON Schema/Pydantic à chaque frontière ; pas de SQL ou shell
  généré par le modèle.
- **Audit** : WHO, WHAT, WHEN, WHERE, WHY, agent, tool, policy, autorisation,
  résultat et corrélation ; aucun secret brut.
- **Vérification** : une confirmation venant d'un système externe est requise
  avant le statut `COMPLETED`.
- **Isolation d'intégration** : API externe uniquement derrière un adaptateur
  déclaré avec mode `MOCK`, `SANDBOX` ou `PRODUCTION`.
- **Isolation des missions** : le CRUD mission filtre toujours par `user_id`
  authentifié ; une mission d'un autre utilisateur est indistinguable d'une
  ressource absente (404), y compris pour mise à jour et suppression.
- **CORS borné** : le Gateway et Identity n'acceptent pas de wildcard pour les
  origines, méthodes ou en-têtes lorsque les credentials sont autorisés.

## Contrats de secret

Les champs ressemblant à `password`, `pin`, `private_key`, `secret`,
`api_key`, `access_token` ou `refresh_token` sont refusés par les modèles de
payload partagés lorsqu'ils apparaissent dans les données de mission,
d'événement ou d'audit. Les références opaques vers un coffre sont permises.

## Non-promesses

La Phase 0 ne revendique pas :

- une authentification production ;
- une rotation KMS réellement branchée ;
- une conformité réglementaire ;
- une résilience disaster recovery testée ;
- une action bancaire, médicale, juridique ou d'urgence exécutée.

Ces éléments nécessitent une implémentation, des tests spécialisés, une revue
humaine et une validation de l'environnement cible.
