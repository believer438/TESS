# Architecture TESS

## Persistance des missions

Lorsque PostgreSQL est disponible, les missions et leurs tâches sont écrites
ensemble. Avant une délégation, l’état `RUNNING` est enregistré. Au démarrage,
les missions inachevées sont restaurées. Une tâche interrompue passe en
`WAITING_EXTERNAL` et sa mission attend une vérification externe. Aucune
opération interrompue n’est relancée automatiquement. La restauration est locale
au processus et ne coordonne pas plusieurs instances concurrentes.

## Vérification et reprise

Un adaptateur métier peut être enregistré avec `task_reconciler.register` pour
une capacité. Il reçoit la tâche et sa clé d’opération et consulte la source
métier. Un résultat confirmé doit fournir une référence et, en cas de succès,
les données vérifiées. Sans adaptateur ou preuve, la tâche reste en attente.
Après vérification de toutes les tâches en attente, le code appelant peut utiliser
`resume_reconciled_mission` avec le contexte courant. Seules les tâches encore
en attente d’exécution sont alors lancées. Les adaptateurs et leur méthode de
consultation doivent être configurés pour chaque intégration réelle.

## Livraison des événements

Le bus attend les abonnés en parallèle. En livraison stricte, une erreur d’un
abonné est remontée après le traitement des autres, ce qui permet à l’outbox
de réessayer. Un nouvel essai peut rappeler un abonné ayant déjà réussi.
Les consommateurs doivent donc accepter une livraison répétée et utiliser
`event_id` pour dédupliquer leurs effets. L’historique en mémoire ne conserve
qu’une entrée par identifiant dans sa fenêtre de rétention.

## Mesure des appels au modèle

Le budget d’une requête de conversation conserve son identifiant de mission
quand une mission est créée. Le relevé distingue l’estimation des jetons
d’entrée des valeurs rapportées par le fournisseur. Il inclut les durées,
modèles et coûts disponibles pour les appels terminés. `cost_complete` indique
si tous les appels ont fourni un coût et qu’aucun fournisseur n’a échoué.
Les plafonds sont configurables dans les variables décrites dans
`docs/configuration.md`. Les relevés ne contiennent pas le texte des prompts.

Lorsque le contexte dépasse son enveloppe, le Core réduit les éléments
facultatifs des requêtes JSON en conservant le contrat système et le message
courant. Le marqueur `_context_omitted` indique une réduction. Si ces éléments
essentiels ne tiennent pas, l’appel est signalé indisponible avant l’envoi.

## Graphe de mission

Le Core valide les identifiants et dépendances d’un plan avant de le publier.
Les tâches sont ajoutées ensemble à la mission pour que les abonnés voient un
graphe complet. Les tâches prêtes sont exécutées par vagues. Si une tâche
attend l’utilisateur, les résultats des autres tâches de la vague sont conservés
avant la mise en attente de la mission.

La délégation asynchrone respecte le délai de chaque tâche. Après expiration,
la tâche passe en attente externe et les étapes suivantes ne démarrent pas.
Une opération déjà transmise peut continuer chez le fournisseur. Son résultat
doit être vérifié avant toute nouvelle tentative. Les outils synchrones des
agents canoniques sont exécutés hors de la boucle événementielle.

## Modes de conversation

Le mode Normal conserve le traitement conversationnel habituel. Réfléchir
demande une synthèse des hypothèses utiles et des conclusions vérifiables,
avec un budget de sortie supérieur sur le chemin de décision structurée.
Recherche déclenche une récupération documentaire dans le Core. Le contexte
de recherche privilégie les sources actives, vérifiées et citées. En leur
absence, le service signale le manque de connaissances. Les références
disponibles sont exposées dans `research_sources`.

La recherche porte sur les connaissances indexées accessibles à l’utilisateur.
Elle ne lance aucune recherche sur le Web sans connecteur dédié configuré.

## Contexte à la demande

Le dialogue peut demander une connaissance, une recherche en mémoire ou une
vue précise de l’état courant. Le Core résout la demande et effectue au plus
un passage complémentaire du modèle. Les extraits transmis sont limités en
nombre et en longueur. Les vues de contexte portent sur les champs demandés,
comme le statut d’un dossier. Une demande sans sujet ou sans vue explicite
reste non résolue. Les résultats complets restent disponibles dans l’état
de traitement sans être envoyés intégralement au modèle.

## Flux nominal

```text
Utilisateur → UI (mobile/web)
           → API Gateway (/api/v1/*)
           → TESS Core Orchestrator
           → Policy Engine
           → Agent Registry (routage)
           → Agents + Tools
           → Event Bus
           → Connectors (integrations externes)
```

## Composants Core (`core/`)

| Composant | Fichier | Rôle |
|-----------|---------|------|
| Orchestrator | `core/orchestrator/orchestrator.ts` | Route intents, crée missions |
| Agent Registry | `core/registry/agent-registry.ts` | Enregistrement dynamique agents |
| Tool Registry | `core/registry/tool-registry.ts` | Outils par agent |
| Mission System | `core/mission/mission-system.ts` | Missions P0–P4 |
| Policy Engine | `core/policy/policy-engine.ts` | Permissions, confirmations |
| Context Engine | `core/context/context-engine.ts` | Contexte user/screen/conversation |
| Memory Store | `core/memory/memory-store.ts` | Mémoire session/mission |
| Event Bus | `core/events/event-bus.ts` | Communication inter-agents |
| API Gateway | `core/api/gateway.ts` | Point d'entrée HTTP stub |

## Principe plug-and-play

Le Core expose `AgentPlugin` et `register()`. Le bootstrap Python enregistre
les quatre agents métier canoniques puis charge, si l'opérateur l'a configuré,
les modules listés dans `TESS_AGENT_PLUGIN_MODULES`. Un module de confiance
expose `create_tess_agents(event_bus=..., tool_registry=...)` et peut déclarer
ses outils avec `register_tess_tools(tool_registry)`. Chaque tool déclaré doit
être enregistré et autoriser explicitement l'ID de l'agent. Les plugins sont
adaptés au registre Core au démarrage; aucun agent historique ou stub n'est
activé implicitement. La configuration vide conserve exactement les quatre
agents canoniques.

## Data Platform (`core/database/`)

Source unique des modèles ORM PostgreSQL — **9 schémas**, **38 tables** (dont OAuth) :

| Schéma | Module | Tables clés |
|--------|--------|-------------|
| `identity` | `core/database/models/identity/` | User, Profile, Session, Device, Consent, ConnectedAccount, OAuthClient, OAuthAuthorizationCode |
| `core` | `core/database/models/core/` | Conversation, Message, Mission, Task, Event |
| `security` | `core/database/models/security/` | Role, Permission, Policy, Approval |
| `organizations` | `core/database/models/organizations/` | Organization, Membership, OrganizationRole |
| `audit` | `core/database/models/audit/` | AuditLog |
| `geo`, `legal`, `commerce`, `devices` | idem | domaines métier |

**Connexion** : `DatabaseManager` async (`core/database/connection.py`) — instance globale `db_manager`, initialisée au lifespan FastAPI (`core/api/app.py`, `core/identity/__init__.py`).

**Services consommateurs** : Identity (`core/identity/services/`) importe les modèles via `core.database.models` ; les schémas Pydantic runtime (missions, audit in-memory) restent dans `core/mission/models.py` et `core/audit/models.py` — ce ne sont pas des duplicatas ORM.

**Migrations** : Alembic (`migrations/`) — révision `001_initial_schemas`.
Les contrats runtime sont complétés par les révisions `005` à `009`; la
révision `009_followups_notifications_preferences` ajoute les tables PostgreSQL
des suivis, notifications et préférences, avec isolation RLS par utilisateur.

## Références

- Spec master : `attached_assets/Pasted--TESS-MASTER-ARCHITECTURE-ENGINEERING-SPECIFICATION-BUI_1786616873917.txt`
- Règles agents : `agents.md`

## Routage et rôle du LLM

Le registre Core actif est la source de vérité du routage des agents. Le moteur
d'intentions conserve un fallback historique uniquement lorsqu'il est créé
sans registre (tests ou intégration isolée). Les agents déclarés par domaine et
par mots-clés dans leurs manifests sont donc routables sans modifier Core.
Le LLM classe ou enrichit une intention et propose un plan validable; il ne
choisit pas une capacité absente du catalogue et n'exécute jamais directement
un tool. Le catalogue transmis au LLM est filtré par domaine et limité aux
champs nécessaires à la requête. Une question sur une capacité précise est
formulée à partir de cette capacité; le repli qui énumère les capacités n'est
utilisé que pour une demande explicite d'inventaire. Le dialogue local conserve
les descriptions compactes des capacités plateforme même si le classifieur ne
marque pas explicitement une relance comme question de capacité; les registres
d'agents et d'outils spécialisés restent transmis à la demande.

Le bootstrap de production instancie le provider configuré une seule fois et
partage cette instance entre le classifieur d'intentions, le planificateur et
le dialogue final. Le choix du fournisseur et du modèle reste une configuration
du déploiement; aucune bascule implicite vers un autre modèle n'est permise.

## Auto-connaissance et vérité des capacités

Chaque tour construit un état borné à partir de faits documentés vérifiés, du
catalogue runtime, des erreurs/champs manquants et des résultats d'exécution.
Le dialogue distingue les faits documentés sur l'identité et la mission, les
agents/outils seulement enregistrés, les capacités réellement disponibles, une
action demandée, son exécution et sa vérification. Un agent canonique encore
stub peut être expliqué lorsqu'il est nommé, mais il n'est ni annoncé comme
opérationnel ni inclus dans l'inventaire des capacités actives.

Le classement reste en lecture seule : une question comme « SupportAgent sert
à quoi ? » est une demande d'information, pas une délégation. Pour y répondre,
le contexte peut contenir la définition nommée ainsi que son état
d'implémentation. Une question sur un danger reçoit la limite vérifiée des
canaux d'urgence et n'est jamais transformée en appel. Aucun résultat
« exécuté » ou « vérifié » ne vient du texte produit par le modèle.

## Suivis événementiels

Les suivis utilisateur sont gérés par `FollowUpService` (`core/tasks/followups.py`).
Ils sont corrélés à une `mission_id` ou une `task_id`, isolés par `user_id` et
déclenchés uniquement par les événements terminaux du bus (`TASK_COMPLETED`,
`TASK_FAILED`, `MISSION_COMPLETED`, `MISSION_FAILED`). Le service publie
`FOLLOW_UP_CREATED` puis `FOLLOW_UP_TRIGGERED`; il n'invente jamais la fin d'un
traitement et ne dépend pas d'un polling externe.
Quand PostgreSQL est disponible, `PostgresFollowUpStore` persiste les suivis
dans `core.follow_ups`; sinon, les suivis sont restaurés depuis
`data/runtime/followups.json` afin de conserver leur état après redémarrage.

Le contrat HTTP est exposé sous `/api/v1/follow-ups` : `POST` crée, `GET`
liste les suivis de l'utilisateur authentifié et `POST /{id}/cancel` annule un
suivi en attente. Le `FollowUpAgent` reste branché sur ce service via le
bootstrap, et l'interface correspondante est `/follow-ups`.

## Streaming conversationnel

`POST /api/v1/chat/stream` est le flux SSE canonique. Il émet des événements
`status`, `activity` (agent et tâche, sans raisonnement privé), `delta`, `meta`
et `[DONE]`. Le frontend tente la route applicative historique puis bascule
vers ce flux SSE canonique si cette route est absente ou indisponible; il ne
traite jamais un flux SSE comme un objet JSON.
Le contrat transmet aussi le mode demandé (`assistant`, `document`, `course`,
`search`, `reflect` ou autre mode déclaré), ainsi que `analysis_mode` et
`long_thinking`, dans le contexte contrôlé de l'orchestrateur. Leur présence ne
vaut pas preuve qu'une recherche ou une analyse externe a été exécutée : les
résultats doivent toujours venir d'un agent ou d'un outil réellement appelé.

La console peut aussi s'abonner à `GET /api/v1/events/stream`. Le flux est
authentifié, filtré sur le `user_id` courant, envoie des heartbeats et publie
les événements opérationnels utiles (`NOTIFICATION_CREATED`, rappels, suivis,
missions et tâches). `MissionSystem` inclut explicitement `payload.user_id`
dans chaque événement de mission/tâche afin que ce filtrage soit vérifiable.
Une lecture REST reste la source de vérité si le flux est
interrompu.

Les agrégats d'observabilité sont exposés par `GET /api/v1/metrics`. La route
réutilise `MetricsStore`, exige `monitoring:read` (ou une permission
administrative) et ne renvoie aucun secret ni payload de provider.

## Conversations

`ConversationService` (`core/conversations/service.py`) enregistre les tours
validés du gateway `/chat` sous l'identifiant de session TESS. Les routes
`GET /api/v1/conversations`, `GET /api/v1/conversations/{id}/messages` et
`DELETE /api/v1/conversations/{id}` filtrent systématiquement par `user_id`.
Quand PostgreSQL est disponible, `PostgresConversationStore` persiste les tours
dans `core.conversations` et `core.messages`, avec un identifiant déterministe
par utilisateur et session, et les requêtes restent filtrées par `user_id`.
Sans PostgreSQL, le développement local utilise
`data/runtime/conversations.json` avec écriture atomique. Le frontend consomme
le même contrat dans les deux modes pour l'historique, la recherche et la
relecture des conversations.

## Mémoire utilisateur

`UserMemoryService` (`core/memory/service.py`) est la façade API de la mémoire
personnelle. Elle n'accepte que les clés déclarées par `UserMemory` (langue,
fuseau, accessibilité, lieux privés et préférences de notification), conserve
un namespace par utilisateur, publie `MEMORY_UPDATED`/`MEMORY_DELETED` et permet
la suppression explicite. En production avec PostgreSQL, les préférences sont
stockées dans `core.user_preferences` avec RLS; en développement dégradé, le
fallback durable est `data/runtime/user-memory.json`. Aucune conversation n'y
est copiée automatiquement. Le frontend le présente sous `/memory` et les routes sont
`GET /api/v1/memory`, `GET /allowed-keys`, `PUT /{key}`, `DELETE /{key}`.

## Dossiers conversationnels et cahiers des charges

`CaseService` (`core/cases/service.py`) ouvre automatiquement un dossier quand
le message décrit un problème réel ou demande une fiche, une plainte ou un
cahier des charges. Le dossier est enrichi par les tours suivants avec une
identité immuable, un historique d'événements et un brouillon factuel
`draft_document`. Le brouillon est sauvegardé mais n'est jamais envoyé à une
autorité sans demande explicite et confirmation.

`CityAgent` peut aussi appeler `city.report_draft` pour enregistrer un brouillon
urbain structuré (type, description, localisation et priorité). L'outil utilise
la session, l'utilisateur et la clé d'idempotence fournis par le Core. Le
résultat porte `submission_status=NOT_SENT`; il ne remplace pas le connecteur
d'urgence et n'annonce aucune transmission externe.

Les dossiers sont isolés par `user_id` et consultables via
`GET /api/v1/cases` et `GET /api/v1/cases/{case_id}`. Une action externe ou un
envoi administratif ne peut être déclaré réussi que lorsqu'un connecteur réel
retourne une preuve vérifiable; sinon le dossier reste dans son état d'attente
ou d'indisponibilité.

## Notifications

`NotificationService` écoute les événements terminaux qui portent un
`user_id` (`REMINDER_DUE`, `FOLLOW_UP_TRIGGERED`, `MISSION_FAILED` et
`TASK_FAILED`). Il crée une notification in-app vérifiable et publie
`NOTIFICATION_CREATED`; la persistance utilise `core.notifications` avec une
clé d'idempotence `(user_id, source_event_id)` quand PostgreSQL est disponible,
ou `data/runtime/notifications.json` en mode dégradé. Aucun email, SMS ou push
externe n'est prétendu sans provider configuré. Les routes authentifiées sont
`/api/v1/notifications`,
`POST /read-all`, `POST /{id}/read` et `DELETE /{id}`. La console les expose
sur `/notifications`.

## Runtime des tâches

`core/tasks/runtime.py` fournit le contrat worker local partagé par les
invocations d'outils et les futures queues externes. `run()` conserve le
chemin synchrone idempotent existant; `submit()` place une tâche en arrière-plan
dans une file bornée, avec priorité `critical/high/normal/low`, concurrence
limitée et rejet contrôlé `TASK_QUEUE_FULL` lorsque la capacité est atteinte.
Les états exposés sont
`PENDING`, `RUNNING`, `PAUSED`, `COMPLETED`, `FAILED` et `CANCELLED`.

La capacité courante, sans payload de tâche, est consultable par
`GET /api/v1/tools/runtime`. Les tâches conversationnelles courtes ne passent
pas par cette file : elles utilisent le Fast Path ou le flux SSE direct.

La pause et l'annulation ne coupent jamais brutalement une intégration déjà en
cours : elles sont acceptées avant l'exécution, et la reprise réutilise la même
clé d'idempotence. Cela évite les doublons et les effets externes partiels,
tout en laissant le contrat remplaçable par Redis ou une queue durable.
La console `/tasks` affiche en plus les étapes `MissionTask` renvoyées par
`GET /api/v1/missions` (agent, tool et état), et rafraîchit uniquement les
missions non terminales toutes les cinq secondes.

### Résultats transmis entre tâches

Un plan peut déclarer `argument_bindings` pour utiliser une valeur produite
par une tâche dont il dépend. Par exemple, une étape peut déclarer
`{"customer_id": {"step_id": "t1", "path": ["customers", 0, "id"]}}`.
`path` part de la sortie de `t1`. Un chemin vide transmet la sortie entière.
La référence est convertie en identifiant de tâche lors de la création du
plan. Les dépendances doivent être déclarées dans `dependencies`.

Les arguments constants restent dans `arguments`. Un même argument ne peut
pas être déclaré dans les deux sections. La résolution se fait avant la
délégation de la tâche suivante, à partir de la sortie enregistrée. Si le
chemin manque, la tâche échoue sans appeler son agent. Le plan enregistré
conserve les références afin de permettre une reprise après interruption.

### Vérifier le modèle configuré

Depuis la racine du dépôt, `python -m tools.check_llm` indique si un modèle
est configuré sans appel réseau. `python -m tools.check_llm --call` effectue
un appel JSON court auprès du fournisseur sélectionné. Cet appel peut être
facturé. Le résultat indique le fournisseur, le modèle, la durée et les tokens
rapportés. Un code de sortie non nul indique une configuration absente, une
réponse invalide ou un échec. Aucun contenu de réponse n'est affiché.

### Lecture documentaire à la demande

Lorsqu'un modèle demande des connaissances par `knowledge_request`, le service
peut retourner une page de catalogue documentaire, les titres de section d'un
document Markdown ou un seul extrait numéroté. Le catalogue contient des
identifiants, des citations et des métadonnées, puis l'extrait est chargé dans
un appel de résolution distinct. Les extraits sont bornés à 2 000 caractères
et les titres à 160 caractères. Le modèle peut ainsi choisir la partie utile
sans recevoir le texte intégral indexé.

Le catalogue est paginé par dix documents et les tables de sections par vingt
entrées. Cette vue porte sur les documents ingérés par `ingest_document`.
Les connaissances canoniques et les résultats d'outils suivent leurs chemins
de résolution dédiés. L'index de recherche sémantique existant reste disponible
pour les demandes formulées par sujet.

### Signal de résultat externe

Un adaptateur peut publier `TASK_EXTERNAL_RESULT_AVAILABLE` avec `mission_id`
et `task_id` lorsque son fournisseur annonce un changement. L'orchestrateur
vérifie que la tâche attend ce fournisseur, puis appelle le vérificateur
enregistré pour sa capacité. Le payload de l'événement n'est jamais copié dans
le résultat de la tâche. Seule la réponse du vérificateur avec référence
métier fait autorité. La mission passe à `PLANNED` quand toutes ses tâches
externes sont réconciliées. La reprise des étapes restantes demeure un appel
explicite à `resume_reconciled_mission`.
