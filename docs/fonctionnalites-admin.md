# T.E.S.S. — Fonctionnalités de l’interface Admin

> Document d’audit et de cadrage. Il décrit ce que l’Admin doit voir, contrôler
> et pouvoir faire à partir de l’architecture, des contrats, du backend et du
> frontend actuellement présents. Il ne constitue pas une autorisation de
> coder ces fonctionnalités.

## 1. État de l’audit

- Date de vérification : 2026-10-02.
- Périmètre : dépôt `ia/`, documentation `docs/`, sources historiques dans
  `attached_assets/`, et frontend officiel référencé par le README dans
  `D:/admin/MES PROJETS/TESS/tess_web_app`.
- Arbre de travail déjà modifié avant cet audit : les modifications existantes
  ont été conservées et ne sont pas attribuées à cet audit.
- Ce fichier est le seul artefact créé par la demande. Aucun code applicatif
  n’a été modifié.

### Légende

- **Présent** : contrat ou interface réellement repéré dans le code.
- **Partiel** : une partie existe, mais le contrôle Admin complet manque.
- **Prévu** : spécifié dans la documentation/roadmap, non livré ou non prouvé.
- **Absent** : aucun contrat ou écran fiable trouvé.
- **À confirmer** : nécessite une décision produit, sécurité ou métier.

## 2. Conclusion exécutive

L’Admin TESS ne doit pas être seulement un tableau de bord. C’est une console
de gouvernance et d’exploitation qui doit relier :

`système → utilisateurs/organisations → capacités → décisions → missions →
événements → données → audit → versions`.

L’interface doit séparer au minimum quatre usages :

1. **Admin plateforme** : identité, permissions, politiques, configuration,
   agents, tools, intégrations, versions et audit.
2. **Opérateur** : missions en cours, approbations, erreurs, escalades,
   reprise, arrêt et verrouillage du runtime.
3. **Admin géo / Mapper** : données géographiques, observations, provenance,
   validation, corrections, versions de carte et collecte terrain.
4. **Admin domaine** : sécurité, urgence, santé, juridique, éducation,
   commerce, finance, maison/IoT, communication et ville, selon le scope.

Une carte 3D de la ville n’est donc pas le cœur obligatoire de l’Admin. La
priorité est une carte géospatiale de confiance, multi-couches et auditée. Une
vue 3D peut devenir une vue spécialisée lorsque les données 3D existent et que
son utilité opérationnelle est démontrée.

## 3. Ce qui existe réellement aujourd’hui

### 3.1 Frontend officiel observé

Le frontend séparé expose actuellement les routes :

`/operations`, `/agents`, `/tasks`, `/tools`, `/reminders`, `/follow-ups`,
`/memory`, `/notifications`, `/security`, `/marketplace`, `/connections`,
`/city`, `/operator`, `/images`, `/library`.

Il s’agit d’un hub TESS authentifié qui mélange des écrans utilisateur,
opérateur et administration. Aucun rôle ou navigation Admin distincte n’a été
repéré dans le frontend audité.

### 3.2 Capacités backend observées

- Santé : `/health`, `/health/system`, `/health/dependencies`.
- Agents : catalogue, détail, santé globale et santé monitoring.
- Tools : registre, contrat, permissions, risque, confirmation et invocation.
- Missions : création, lecture, modification, suppression et étapes agent/tool.
- Monitoring : dashboard, agents, système, missions, sécurité, alertes et
  patrouille.
- Autonomie : état du runtime, arrêt, reprise, verrouillage, déverrouillage et
  décisions d’approbation.
- Ville : snapshot Goma, recherche de lieux, détail, résolution de noms et
  voisins.
- Événements : flux SSE authentifié et événements opérationnels.
- Métriques : agrégats protégés par `monitoring:read` ou permission admin.
- Conventions utilisateur : conversations, fichiers, dossiers, mémoire,
  notifications, rappels et suivis.
- Connecteurs : catalogue et connexions, mais en Phase 0 en mode mock.
- Marketplace : capacités/skills déclarés et installation simulée selon la
  documentation de l’écran.

### 3.3 Ce qui n’est pas présent dans ce dépôt

Les anciens documents et `tools/ux-audit.mjs` mentionnent une application
`apps/tess-control` avec `ControlCenter`, `EventWall`, `ApprovalQueue`,
`MissionTable`, `WorkflowGraph` et `MapStubPanel`. Ce chemin n’est pas présent
dans l’arbre audité. Le frontend officiel est dans un dossier séparé et ne
contient pas cette console ControlCenter telle que décrite par ces documents.
Cette divergence doit être résolue avant de considérer l’Admin comme livré.

## 4. Ce que l’Admin doit voir

### 4.1 Accueil — cockpit de confiance

Afficher, avec date de mesure et fraîcheur :

- état global : opérationnel, dégradé, arrêt contrôlé ou verrouillage ;
- missions actives, bloquées, en timeout, escaladées, échouées et en attente ;
- approbations en attente, classées P0–P4 et par niveau de risque ;
- agents online, degraded, offline, disabled, stale et en boucle ;
- workers actifs, jobs en retry, DLQ et jobs anciens ;
- API Gateway, Core, Identity, AI Gateway, base, cache, bus, stockage,
  recherche, géo et connecteurs ;
- latence, taux d’erreur, débit, profondeur de file, synchronisation et
  disponibilité ;
- événements de sécurité critiques et actions bloquées ;
- usage, tokens, coût et erreurs IA — sans secret ni payload fournisseur ;
- dernière sauvegarde, restauration testée, migrations et version déployée ;
- liens directs vers la mission, l’alerte ou l’approbation nécessitant une
  action.

Le cockpit ne doit jamais afficher « succès » lorsqu’il n’existe pas de preuve
de vérification provenant du worker ou de l’intégration.

### 4.2 Missions et exécution

Pour chaque mission, l’Admin/Opérateur doit voir :

- `mission_id`, utilisateur/organisation autorisée, priorité P0–P4, intent,
  création, durée et corrélation ;
- cycle complet : CREATED, CLASSIFIED, PLANNED, WAITING_APPROVAL,
  AUTHORIZED, RUNNING, WAITING_EXTERNAL_SERVICE, WAITING_HUMAN, COMPLETED,
  FAILED, CANCELLED ou EXPIRED ;
- tâches, dépendances, agent, tool, worker, tentative, retry, timeout et DLQ ;
- plan proposé, policy appliquée, permissions demandées, approbation et
  confirmation ;
- entrée autorisée, contexte utilisé, sortie vérifiée, preuve externe et
  réponse finale ;
- erreurs, blocages, escalades, prochaine action et propriétaire humain ;
- timeline corrélée par `request_id`, `correlation_id`, `mission_id`,
  `task_id`, `tool_call_id`, `event_id` et `audit_id` ;
- mode replay déterministe, en lecture seule, avec version du code, agent,
  modèle, tool, policy et données utilisés.

Actions contrôlées : filtrer, rechercher, assigner/reprendre, escalader,
annuler, relancer uniquement une étape idempotente, mettre en pause et ajouter
une note. La suppression brute d’une mission ne doit pas remplacer son audit.

### 4.3 Décisions de TESS : ce que l’Admin doit observer

TESS ne prend pas une décision unique. L’interface doit distinguer et relier :

1. **Compréhension / classification** : intention, domaine, confiance,
   informations manquantes et mode conversationnel.
2. **Contexte** : données de session, mission, utilisateur, organisation,
   mémoire autorisée et sources consultées.
3. **Risque** : niveau, signaux détectés, prompt injection, anomalie,
   sensibilité des données et impact potentiel.
4. **Capacité** : agent/tool choisis, justification de capacité, version du
   registre et capacités alternatives.
5. **Plan** : étapes, dépendances, parallélisme, préconditions et plan de
   repli.
6. **Policy / permission** : autorisé/refusé, règles appliquées, RBAC/ABAC,
   consentement requis, confirmation requise et escalade humaine.
7. **Approbation humaine** : demande, risque, contexte présenté, décision,
   motif, identité de l’opérateur, date et expiration.
8. **Exécution** : tool call, worker, integration, retries et idempotence.
9. **Vérification** : preuve obtenue, résultat confirmé, incertain ou absent.
10. **Supervision** : continuer, réassigner, arrêter, escalader ou signaler une
    boucle.
11. **Réponse** : ce qui a été affirmé à l’utilisateur, avec provenance et
    limites.

L’Admin doit pouvoir répondre à : « Pourquoi TESS a-t-il proposé cette action ?
Qu’est-ce qui a été réellement exécuté ? Qui ou quelle policy l’a autorisée ?
Quelle preuve existe ? » Les raisonnements privés ou secrets ne doivent pas
être affichés ; seuls les éléments structurés, nécessaires et auditables le
sont.

### 4.4 Agents, tools et workflows

Pour chaque agent : manifest, version, domaine, risque, permissions, tools,
scope, interdictions, santé, dernière activité, erreurs, coût, missions
récentes, dépendances et compatibilité.

Pour chaque tool : schéma d’entrée/sortie, agent autorisé, permissions, risque,
confirmation, effets secondaires, timeouts, idempotence, intégration appelée,
version et historique d’invocation.

Pour chaque workflow : version, domaine, priorité, étapes, agents, actions,
approbations, compensations, tests, statut d’activation et environnement.

Actions Admin : activer/désactiver selon permission, mettre en quarantaine,
publier une version validée, comparer deux manifests, lancer un health check,
inspecter les contrats et demander une validation staging. Ajouter un agent
doit rester registry-driven et ne doit pas modifier le Core.

### 4.5 Sécurité, identité, permissions et audit

- utilisateurs, organisations, memberships, rôles et périmètres ;
- sessions, appareils, MFA, OAuth/OIDC, révocation et connexions ;
- RBAC + ABAC : qui peut lire, agir, approuver, voir quelle donnée, pour quelle
  organisation, localisation et durée ;
- politiques, exceptions, seuils de risque et version de policy ;
- secrets jamais visibles en clair ; seulement statut, rotation, expiration et
  fournisseur ;
- événements de sécurité : tentative, blocage, escalade, IDOR, injection,
  SSRF, replay, abus de tool, fuite de secret et changement de privilège ;
- audit append-only WHO/WHAT/WHEN/WHY avec corrélation et export contrôlé ;
- preuves de séparation des tenants et des données privées.

Actions sensibles : modifier une policy, changer un rôle, désactiver un agent,
publier une donnée, arrêter le runtime, lancer un dispatch, connecter un
fournisseur ou purger une donnée doivent exiger permission, confirmation,
motif, journal d’audit et, selon le risque, double contrôle.

### 4.6 Données, mémoire, documents et connaissances

L’Admin doit différencier et gouverner : mémoire utilisateur, conversation,
mission, organisation, connaissance ville, connaissance juridique,
appareil/IoT, fichiers, cas et feedbacks d’apprentissage.

Pour chaque donnée : propriétaire, tenant, classification, consentement,
source, date, rétention, accès, chiffrement, version, suppression et statut de
publication. Le RAG doit afficher les sources et la version de la connaissance.

### 4.7 Intégrations, workers et coûts

- connecteur, fournisseur, environnement, mode MOCK/SANDBOX/PRODUCTION,
  opérations, scopes, santé, dernier webhook et erreurs ;
- aucun affichage de token, PIN, payload brut sensible ou secret ;
- workers : queue, retry, DLQ, verrou, idempotency key et durée ;
- AI Gateway : modèle approuvé, routeur, latence, tokens, coût, fallback,
  safety filter et erreurs par modèle ;
- déploiements, migrations, feature flags, versions et rollback approuvé.

## 5. Cartographie TESS : ce qu’elle est réellement

### 5.1 État actuel confirmé

Le service `CityKnowledgeService` expose une connaissance locale de Goma en
mode `PHASE0_SEED`, issue d’un graphe local. Les données observables sont des
nœuds et relations : nom, noms locaux, type, latitude/longitude, attributs,
sources, confiance, fraîcheur et date de récupération. L’UI `/city` permet :

- consulter le snapshot ;
- rechercher par texte et type ;
- ouvrir un lieu ;
- voir ses voisins/relations ;
- voir confiance, sources et fraîcheur.

Ce n’est pas encore une carte interactive. Le backend ne prouve pas une
cartographie 2D ou 3D affichée, un éditeur spatial, un GPS de collecte, un
road graph exploitable complet, une imagerie temps réel ou une vue terrain.

Les connecteurs maps sont en `PHASE_0_MOCK_ONLY`. Les modèles de base de
données prévoient des coordonnées et `geometry`, mais leur présence ne prouve
pas que ces données sont alimentées, publiées ou rendues dans l’interface.

### 5.2 Ce que TESS doit cartographier progressivement

La carte doit être multi-couches, avec provenance et statut séparés :

1. terrain : altitude, pentes, lac, volcan, végétation, cours d’eau ;
2. routes : géométrie, nom, alias, surface, largeur, type, sens, connexions ;
3. bâtiments : empreinte, type, étage si vérifié, accès et usages autorisés ;
4. quartiers et limites administratives ;
5. institutions, hôpitaux, écoles, universités et services publics ;
6. commerces, marchés, repères et lieux locaux ;
7. transport, mobilité, trafic et incidents ;
8. événements et infrastructures ;
9. noms locaux, alias et relations spatiales ;
10. images et signatures visuelles autorisées ;
11. observations terrain et changements temporels ;
12. capteurs, IoT, drones ou médias autorisés, avec politique de vie privée.

Chaque donnée doit distinguer : `OFFICIAL_DATA`, `VERIFIED_DATA`,
`USER_OBSERVATION`, `AI_INFERENCE` et `PREDICTION`. Une observation n’est
jamais automatiquement une vérité :

`PROPOSED → REVIEWED → VERIFIED → PUBLISHED`.

### 5.3 Interface Geo Admin / TESS Mapper à prévoir

- carte 2D interactive avec zoom, recherche, géolocalisation et légende ;
- bascule des couches et filtre par source, confiance, fraîcheur, statut,
  date, quartier, collecteur et type de donnée ;
- panneau de détail : géométrie, attributs, alias, sources, versions,
  observations concurrentes et historique ;
- file des données proposées/non vérifiées ;
- comparaison avant/après et restauration d’une version géographique ;
- accepter, rejeter, corriger, fusionner, scinder, dépublier et demander une
  seconde vérification, avec motif et audit ;
- création contrôlée d’un lieu, route, bâtiment, commerce, repère, alias,
  observation ou photo ;
- collecte terrain : GPS, précision, timestamp, orientation, appareil,
  collecteur et hors-ligne ;
- masquage des visages et plaques avant stockage/publication ;
- contrôle de licence et provenance de chaque source ;
- export/import autorisé, validé et versionné ;
- vue des conflits et des données privées non publiées.

### 5.4 Faut-il une carte 3D ?

**Pas comme exigence Phase 0.** Une vue 3D est pertinente pour : relief,
volcan, pentes, bâtiments, infrastructures, simulation d’incident et
planification urbaine. Elle devient un module Geo spécialisé lorsque TESS
dispose de géométries 3D, altitude, imagerie autorisée, droits de diffusion,
performance et règles de confidentialité.

La priorité produit recommandée est :

`graphe fiable → carte 2D multi-couches → Mapper et validation → historique
géospatial → relief/3D ciblé`.

La 3D ne doit pas donner une illusion de précision. Chaque objet affiché doit
conserver source, confiance, date et statut.

## 6. Commandes Admin et limites

### Autorisées avec permissions adaptées

- consulter, filtrer et exporter les données autorisées ;
- approuver/rejeter une action ou une observation ;
- arrêter, reprendre ou verrouiller le runtime ;
- mettre en pause, reprendre, annuler ou escalader une mission selon policy ;
- désactiver/quarantainer une capacité défaillante ;
- gérer utilisateurs, rôles, organisations et sessions ;
- gérer versions, workflows, policies et connecteurs avec audit ;
- lancer une patrouille ou un diagnostic non destructif ;
- publier une donnée géo après vérification et licence contrôlée.

### Interdites ou soumises à garde-fous forts

- donner à un modèle l’autorité directe sur une action critique ;
- confirmer un paiement, appel, urgence, dispatch ou contact sans preuve ;
- modifier l’audit ou effacer une trace sensible ;
- exposer secrets, tokens, données privées ou mémoire d’un autre tenant ;
- publier automatiquement une observation ou un lieu privé ;
- connecter un fournisseur réel depuis un écran Phase 0 mock ;
- exécuter un tool hors de son schéma, agent, permission ou policy ;
- présenter une inférence IA ou une prédiction comme donnée officielle.

## 7. Manques prioritaires identifiés

### P0 — sécurité et vérité opérationnelle

- séparer les surfaces Admin, Operator et utilisateur ;
- protéger chaque écran par rôle, tenant, scope et permission côté serveur ;
- journaliser et rejouer les décisions structurées ;
- afficher preuve, provenance, fraîcheur et statut de toute affirmation ;
- fournir audit complet, approbations, arrêt/lockdown et mission replay ;
- distinguer clairement MOCK, SANDBOX et PRODUCTION ;
- rendre visibles worker, queue, retry, DLQ et synchronisation.

### P1 — exploitation et données

- cockpit dashboard unifié ;
- suivi mission détaillé et event wall filtrable P0–P4 ;
- coût/usage AI Gateway ;
- catalogue de versions et rollback contrôlé ;
- Geo Admin/Mapper avec workflow de validation ;
- carte 2D multi-couches et historique géospatial ;
- gestion des sources, licences, conflits et rétention.

### P2 — ville et maturité

- dataset visuel géolocalisé ;
- géolocalisation multimodale avec candidats et confiance ;
- relief et 3D ciblée ;
- trafic, incidents, capteurs, média autorisé et analytics ville ;
- simulations, scénarios et comparaison temporelle ;
- contrôles de confidentialité avancés pour street-level, drone et IoT.

## 8. Vérifications à exécuter avant toute implémentation

1. Décider si le frontend séparé devient officiellement `apps/admin` ou reste
   une application commune avec surfaces par rôle.
2. Réconcilier les documents qui décrivent `tess-control` avec les fichiers
   réellement versionnés.
3. Définir les permissions Admin/Operator/Mapper et leurs limites ABAC.
4. Définir le contrat canonique des décisions et du mission replay.
5. Confirmer quelles tables géo sont alimentées, migrées et publiables.
6. Confirmer les sources et licences de carte, imagerie et données locales.
7. Tester tenant isolation, audit append-only, secrets, approbation et
   verrouillage sur staging.
8. Définir les métriques SLO, coûts, rétention et alertes.
9. Valider le périmètre réel Phase 0 avant d’annoncer une fonctionnalité.
10. Produire un ADR pour toute décision structurante : carte 3D, publication
    géo, rôle Admin global, données live, drone, IoT ou fournisseurs réels.

## 9. Écosystème humain et institutionnel à administrer

L’Admin doit gérer un **Ecosystem Registry** : la carte opérationnelle des
personnes, organisations, autorités, services, responsabilités, capacités,
territoires et canaux réellement connus par TESS. Ce registre complète la
cartographie physique de la ville ; il ne doit pas être remplacé par une liste
statique de numéros ou de services codés en dur.

### 9.1 Modèle de confiance

Ne pas réduire une personne à `user.role`. Le modèle doit séparer :

`PERSON → ACCOUNT → IDENTITY → MEMBERSHIP → ROLE → ORGANIZATION →
CAPABILITY → TERRITORY → PERMISSION`.

Une même personne peut être citoyen et membre vérifié d’une organisation. Une
fonction comme « chef d’avenue » doit comporter au minimum : organisation,
territoire, capacités, date de début, date d’expiration éventuelle, niveau de
vérification, statut (`CLAIMED`, `PENDING`, `VERIFIED`, `ACTIVE`, `EXPIRED`,
`REVOKED`) et preuves autorisées.

L’Admin doit pouvoir voir et contrôler :

- identité, compte TESS et identités vérifiées ;
- rôles et responsabilités, sans les confondre avec un rôle global ;
- organisations, institutions, autorités et services ;
- capacités réellement déclarées et capacités autorisées ;
- territoires couverts et hiérarchie ville → commune → quartier → avenue →
  bâtiment/lieu ;
- points de contact, canaux, horaires et disponibilité, uniquement lorsqu’ils
  sont établis par une source autorisée ;
- relations `member_of`, `responsible_for`, `reports_to`, `provides`,
  `coordinates_with` et leur provenance ;
- historique de vérification, expiration, révocation et audit.

Une affirmation utilisateur ne doit jamais activer automatiquement un rôle ou
une permission. Le backend reste l’autorité ; l’interface ne fait que refléter
les responsabilités vérifiées et le périmètre ABAC accordé.

### 9.2 Service gaps et capacités non couvertes

Quand une situation requiert une capacité ou un interlocuteur absent du
registre, TESS doit créer un objet `SERVICE_GAP` / `UNRESOLVED_CAPABILITY` au
lieu d’inventer une solution. L’Admin doit voir :

- besoin ou capacité manquante ;
- territoire concerné ;
- dossier et signalement à l’origine ;
- priorité, statut, date de détection et fréquence ;
- acteurs recherchés, acteurs trouvés et alternatives autorisées ;
- raisons d’absence, d’indisponibilité ou de non-vérification ;
- responsable de la résolution et prochaine revue.

L’Admin doit pouvoir enregistrer, avec vérification et audit :

`Organization → Service → Role → Capability → Contact → Territory`.

Les tableaux de couverture (santé, urgence, assainissement, administration,
etc.) doivent être calculés à partir de critères réels : présence d’un acteur
`VERIFIED/ACTIVE`, capacité correspondante, territoire couvert, fraîcheur et
disponibilité connue. Aucun pourcentage ne doit être inventé ou présenté comme
une mesure fiable sans définition de calcul.

### 9.3 Dossiers, coordination et suivi

Une situation importante doit devenir un `CASE`, même lorsqu’aucun acteur n’a
été trouvé. L’Admin doit pouvoir consulter :

- situation, déclarant et localisation autorisée ;
- besoins, capacités recherchées, acteurs trouvés et manquants ;
- participants, organisations, tâches, communications et réponses ;
- preuves autorisées, décisions, échéances, suivis, escalades et audit ;
- statut, propriétaire, prochaine action et motif de blocage.

Le routage observable doit suivre :

`USER INPUT → ORCHESTRATOR → LLM → SITUATION → BESOINS → CAPACITÉS →
ACTEURS → PERMISSIONS/DISPONIBILITÉ → PLAN → CONTACT → RÉPONSES →
VÉRIFICATION → SUITE OU RÉSOLUTION`.

La chaîne peut coordonner plusieurs acteurs en parallèle, mais elle doit être
construite à partir du registre, du territoire, des capacités et des policies.
Elle ne doit pas être codée comme `problème → personne fixe`. Chaque acteur ne
reçoit que les données nécessaires à son rôle.

L’Admin doit surveiller les `FOLLOW-UP` et `CASE WATCHER` sur les réponses,
échéances, changements d’état, disponibilité et escalades. Un job planifié
réveille le système ; il ne remplace pas la réévaluation par Core,
l’Orchestrator et les policies. Les types à distinguer sont temporel,
événementiel, conditionnel, géographique, humain et critique.

### 9.4 Interface adaptative

TESS Citizen reste l’interface générale. Des modules supplémentaires peuvent
apparaître uniquement après vérification backend :

- citoyen : demandes, situations, notifications et profil ;
- responsable local vérifié : signalements de son secteur, vérifications,
  situations et suivis autorisés ;
- médecin ou professionnel vérifié : missions, situations et coordination
  relevant de son périmètre ;
- autorité ou organisation : demandes, services, dossiers et coordination
  autorisés.

L’Admin doit voir quelles responsabilités ont activé quels modules, selon
quelles permissions et quel territoire. Un responsable local ne doit pas voir
les conversations privées, dossiers médicaux ou données sans rapport avec sa
fonction. Les instructions internes telles que `DISCOVER_CAPABILITIES`,
`FIND_CONTACTS`, `CONTACT_PERSON`, `CREATE_FOLLOWUP` et `ESCALATE` restent
internes ; elles ne doivent pas apparaître à l’utilisateur.

### 9.5 Règle d’absence et de vérité

Si aucun interlocuteur vérifié n’existe, l’Admin doit voir clairement :

> besoin identifié, aucun interlocuteur vérifié enregistré, alternatives
> autorisées recherchées, dossier conservé, service gap créé et prochaine
> action de suivi.

TESS ne doit jamais inventer un nom, choisir un contact par ressemblance,
utiliser un numéro trouvé arbitrairement, prétendre avoir contacté quelqu’un ou
fermer silencieusement le dossier. La transparence sur l’absence est une
fonction Admin et une exigence de sécurité.

## 10. Sources vérifiées

- `agents.md`
- `docs/architecture.md`
- `docs/TESS_MASTER_SPEC.md`
- `docs/roadmap.md`
- `docs/architecture/phase-0-system.md`
- `docs/security/THREAT_MODEL.md`
- `docs/operations/OPERATIONS.md`
- `docs/team/geo-ville.md`
- `docs/team/surveillance.md`
- `docs/team/city-intelligence.md`
- `docs/ux/control-corrections.md`
- `core/api/routes/*.py`, `core/monitoring/routes.py`, `core/city/service.py`
- `connectors/registry.json`, `agents/manifests/`, `workflows/`
- `D:/admin/MES PROJETS/TESS/tess_web_app/src/App.tsx`
- `D:/admin/MES PROJETS/TESS/tess_web_app/src/components/TessPageLayout.tsx`
- pages frontend `TessOperatorPage`, `TessCityPage`, `TessOperationsPage`,
  `TessAgentsPage`, `TessTasksPage`, `TessToolsPage` et `TessSecurityPage`.

## 11. Historique de révision

### 2026-10-02 — v0.1 — audit initial

- Création du fichier après lecture des règles locales, architecture,
  spécification Phase 0, roadmap, sécurité, géo, monitoring, routes backend,
  registres et frontend officiel.
- Ajout de la distinction Présent/Partiel/Prévu/Absent.
- Correction de l’hypothèse « carte 3D actuelle » : non confirmée ; référentiel
  local graphe Goma `PHASE0_SEED` confirmé.
- Ajout des décisions structurées à rendre visibles, des contrôles Admin et
  du périmètre Geo Admin/Mapper.
- Aucun code applicatif modifié.

### 2026-10-02 — v0.2 — extension Ecosystem Registry

- Ajout du registre des personnes, identités, organisations, responsabilités,
  capacités, territoires, contacts et relations vérifiées.
- Ajout des `SERVICE_GAP` / `UNRESOLVED_CAPABILITY` et de la couverture réelle
  de l’écosystème.
- Ajout des CASE, watchers, suivis, coordination multi-acteurs et règles de
  transparence lorsqu’aucun interlocuteur vérifié n’existe.
- Ajout du lien entre responsabilités vérifiées et interface Citizen
  adaptative.
