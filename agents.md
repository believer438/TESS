# T.E.S.S — règles pour les agents de développement

## 1. Périmètre

Ce fichier est la règle locale de travail pour tout agent qui modifie
`T.E.S.S/`. La spécification complète se trouve dans
`attached_assets/` et `docs/architecture.md`.

La priorité est :

`SAFETY > SECURITY > DATA INTEGRITY > CORRECTNESS > RELIABILITY > MAINTAINABILITY > PERFORMANCE`.

## 2. Comprendre avant de modifier

Avant toute modification importante :

1. lire ce fichier ;
2. lire le document d'architecture concerné ;
3. rechercher les consommateurs du contrat ;
4. vérifier les migrations, tests et manifests existants ;
5. proposer un ADR si la décision est structurante ;
6. modifier uniquement le domaine concerné ;
7. tester et documenter le changement.

Ne jamais créer une seconde version d'un contrat sans justification et période
de compatibilité.

## 2.1 Consignes permanentes du propriétaire

Avant chaque intervention, relire les spécifications `../00_AGENT.md` à
`../09_INFRASTRUCTURE_TESTS_AND_ROADMAP.md`, les documents texte de référence (notamment
Markdown) de `attached_assets/` et les documents de cadrage à la racine de `tests/`. Ces textes
décrivent l'intention métier et doivent rester le contexte de référence des tâches
suivantes. Ne jamais recopier tout leur contenu dans un prompt envoyé au modèle.

- Garder le runtime léger, modulaire et événementiel. Le Core Python pilote les états,
  les événements, les permissions et l'exécution effective des outils.
- Utiliser un seul modèle configurable par déploiement pour le raisonnement T.E.S.S.;
  aucun fallback silencieux vers un second modèle ou fournisseur.
- Limiter chaque appel LLM au contexte directement utile. Commencer par des catalogues,
  plans, métadonnées et résumés; charger les extraits ou données détaillées à la demande.
  Si une donnée nécessaire manque, demander une précision ou appeler une capacité de
  lecture autorisée au lieu d'inventer ou d'envoyer tout le corpus.
- Ne pas coder en dur le jugement métier qui relève du modèle. Garder déterministes les
  contrôles techniques de sécurité, schémas, permissions, limites, confirmations, audit
  et vérification des résultats.
- Aucune réponse destinée à l'utilisateur ne doit être préécrite, codée en dur ou
  sélectionnée depuis un gabarit conversationnel, y compris pour les salutations,
  l'identité de T.E.S.S., ses capacités, les erreurs métier ou les indisponibilités.
  Le modèle doit formuler chaque réponse à partir du contexte utile, des faits runtime
  vérifiés, des résultats d'outils et des sources autorisées. Une réponse ne doit pas
  être remplacée par une phrase fixe simplement parce que la question est fréquente
  ou facile. Le Core détermine les permissions, les validations, les états et les
  résultats d'exécution; il transmet ces faits au modèle pour formulation. Les refus,
  clarifications et indisponibilités restent obligatoires quand l'état l'exige, mais
  leur formulation conversationnelle vient du modèle. Les codes et structures d'erreur
  destinés aux API restent déterministes; ils ne constituent pas des réponses de chat.
  La variation de formulation ne doit jamais être artificielle : aucune randomisation
  ne peut modifier les faits, permissions ou décisions vérifiés.
- Si une clé, un service ou un identifiant externe manque, l'inscrire dans
  `docs/DEVELOPMENT_GAPS.md` et continuer les tâches locales indépendantes.
- B-ID reste la source centrale d'identité selon les règles du dépôt parent. Aucun secret
  ne va dans le code, les prompts, le frontend ou Git.

## 3. Frontières obligatoires

Les couches restent séparées :

`UI → API/Gateway → Core → Orchestrator → Agent → Tool → Worker/Service → Integration → système externe`.

- un **agent** raisonne, classe, planifie ou coordonne ;
- un **tool** décrit une capacité appelée avec un schéma validé ;
- un **worker** exécute une tâche asynchrone ;
- un **service** fournit une capacité applicative durable ;
- une **integration** adapte un système externe.

Un agent ne lit jamais directement une base externe. Il passe par un tool puis
un service d'intégration.

## 4. Ajouter un agent plug-and-play

Le contrat Python de production est défini dans `agents/base/agent.py`.

1. Créer un module Python de plugin déployé avec TESS et implémenter un ou
   plusieurs `AgentPlugin` avec une `AgentDefinition` explicite ;
2. Déclarer permissions, tools, scope, risque et limites métier ;
3. Exposer `create_tess_agents(event_bus=..., tool_registry=...)` ;
4. Si le plugin fournit des tools, les enregistrer dans
   `register_tess_tools(tool_registry)` avec un schéma, des permissions, un
   risque et l'ID du plugin dans `agent_ids`. L'agent doit déclarer toutes les
   permissions demandées par ses tools ;
5. Ajouter le nom du module à `TESS_AGENT_PLUGIN_MODULES` dans la configuration
   serveur. Cette variable est une allowlist de code de confiance et ne doit
   jamais être fournie par une requête utilisateur ;
6. Pour une capacité externe asynchrone, exposer au besoin
   `register_tess_task_verifiers(task_reconciler)` afin d'enregistrer le
   vérificateur métier appelé sur `TASK_EXTERNAL_RESULT_AVAILABLE` ;
7. Ajouter tests, documentation et workflow si applicable, puis valider en
   staging avant activation.

Au démarrage, le bootstrap refuse un agent mal formé, un tool absent, un tool
qui n'autorise pas l'agent ou une permission de tool omise du contrat agent.
Sans module configuré, les agents canoniques définis dans
`agents/canonical/agents.py` restent les seuls agents métier actifs.

## 5. Interdictions Phase 0

- pas de logique métier avancée durant la Phase 0 ;
- pas de fausse confirmation d'achat, paiement, appel, urgence ou contact ;
- pas d'accès direct d'un agent à une intégration ;
- pas de secrets dans le code ;
- pas de changement silencieux d'API.

## 6. Structure cible

```text
T.E.S.S/
├── core/           # TESS Core — stable, ne pas modifier pour ajouter agents
├── agents/         # Agents plug-and-play
├── apps/           # Applications (mobile, web, control, marketplace)
├── connectors/     # Intégrations externes
├── workflows/      # Scénarios YAML/JSON
├── ui/             # Design system partagé
└── docs/           # Documentation
```
