# Éléments à configurer ou à confirmer

Ce document suit les dépendances externes qui empêchent de vérifier une exécution
de bout en bout. Leur absence ne bloque pas le développement local : le runtime doit
renvoyer un état explicite `UNAVAILABLE` et les tâches indépendantes continuent.

## Parcours métier prioritaire — signalement, dossier et coordination

La priorité produit de T.E.S.S. est de comprendre et orchestrer les demandes
citoyennes : recueillir les précisions, créer et suivre un dossier, orienter
vers le service concerné, puis appeler ou transmettre une demande par un canal
autorisé lorsque ce canal est réellement configuré. Le Core doit conserver la
maîtrise des permissions, confirmations, états et vérification des retours.

État observé dans le dépôt :

- `CaseService` et les tools `case.create`, `case.get` et `case.add_event`
  gèrent les dossiers locaux appartenant à l'utilisateur; `case.create` exige
  un contexte de session serveur et une clé d'idempotence.
- `city.report_draft` crée un brouillon privé de signalement urbain et renvoie
  explicitement `submission_status=NOT_SENT`. Ce résultat ne signifie ni
  transmission à une autorité ni déclenchement d'une intervention.
- `CityAgent` fait partie des cinq agents canoniques actifs et déclare
  `send_emergency_alert`, mais la présence du tool dans le registre ne prouve
  pas qu'un connecteur d'urgence réel est opérationnel.
- `CallAgent` est maintenant un agent canonique dédié avec le tool `make_call`,
  la permission `communication:call`, une destination et un motif requis, et
  une confirmation attachée au hash de l’utilisateur, de la session, du tool et
  des paramètres, conservée sur le dossier et expirant après dix minutes. Un
  booléen seul ou une opération modifiée ne passe pas. Le provider télécom du
  dépôt reste un mock fermé qui renvoie `UNAVAILABLE`; aucun appel téléphonique
  réel n'est vérifié ici.
- Le dispatch de coordination réclame maintenant un plan avant transport,
  refuse le rejeu après livraison, et garde `OUTCOME_UNKNOWN` lorsqu'un timeout
  ne permet pas de savoir si le service a reçu la demande. La réclamation
  PostgreSQL est conditionnelle et multi-instance. L'API exige aussi le scope
  `coordination:dispatch`; une confirmation à usage unique lie le plan au
  message et aux destinataires vérifiés. Avant un transport réel, il reste à
  configurer une clé d'idempotence fournisseur ou réconcilier manuellement les
  dispatchs restés `DISPATCHING`/`OUTCOME_UNKNOWN` (ADR-022).
- Le parcours conversationnel persiste maintenant le dossier avant de créer
  les plans de coordination. Les plans liés au même besoin d'un dossier gardent
  un identifiant déterministe, ce qui permet de reprendre après interruption
  sans créer un deuxième plan.
- Le cycle de vie des dossiers publie les événements `CASE_CREATED`,
  `CASE_UPDATED` et `CASE_STATUS_CHANGED` sur le bus et le flux SSE du
  propriétaire. Ces événements ne contiennent pas la description du signalement;
  les routes de dossier restent la source de vérité si le flux temps réel est
  interrompu.
- Le module historique `agents/communication/call_agent.py` reste un stub de
  compatibilité et ne constitue pas le chemin de production.
- L'invocation directe lie maintenant `X-Idempotency-Key` à l'utilisateur, à
  la session authentifiée, au tool, à l'agent et aux paramètres. Une autre
  charge utile sous la même clé reçoit HTTP 409. Le runtime ne rejoue pas les
  tools dont le contrat ne déclare pas l'idempotence. Son registre direct
  reste en mémoire dans un processus : la durabilité multi-instance et la
  garantie du fournisseur ne sont pas acquises. Voir ADR-021.

À réaliser avant de présenter la coordination externe comme opérationnelle :

- [ ] Définir les services réels qui reçoivent les signalements, alertes et
  demandes d'appel, leurs contrats d'API, identifiants d'opération, propriétaires
  et statuts faisant autorité.
- [ ] Configurer les secrets et identifiants dans l'environnement privé, puis
  vérifier les modes et réponses réelles de chaque connecteur sans envoyer de
  demande réelle non autorisée.
- [ ] Formaliser les règles de confirmation, consentement, escalade humaine,
  horaires et données minimales pour les appels et transmissions sensibles.
- [ ] Configurer la base PostgreSQL partagée en production : elle consomme
  atomiquement chaque binding (ADR-020). Le repli JSON ne couvre que les
  requêtes du même processus. Ajouter une clé d'idempotence comprise par le
  fournisseur télécom et la réconciliation des résultats incertains avant
  tout appel réel; un binding consommé n'est jamais rejoué automatiquement.
- [ ] Ajouter un parcours intégré couvrant clarification, dossier idempotent,
  autorisation, action connecteur, résultat vérifié, suivi et réponse fidèle;
  tester aussi l'indisponibilité et le résultat externe incertain.

Ces dépendances n'empêchent pas de renforcer localement le routage, les
clarifications, les contrats et le suivi des dossiers. Tant qu'un retour
externe vérifiable manque, le statut doit rester brouillon, en attente ou
indisponible selon le résultat réel.

## Modèle LLM

- [ ] Choisir un seul fournisseur et un seul modèle pour le déploiement T.E.S.S.
- [x] Vérification locale du 2026-12-31 : Ollama `0.40.26` répond sur
  `127.0.0.1:11434`; `qwen3:0.6b` est installé (522 MB) et ses couches sont
  stockées sous `D:\Ollama\models`. La machine a environ 2,7 Go libres sur C:
  et 17,9 Go sur D:. L'API TESS a démarré avec ce provider et PostgreSQL.
- [x] Campagne de 24 scénarios transverses exécutée avec `qwen3:0.6b` et revue
  dans `artifacts/llm-evaluation/qwen3-0.6b-transversal-v2.jsonl` : 1 conforme,
  9 partiels et 14 échecs. Les réponses mettent en évidence des réponses vides,
  un routage imprécis, des pertes de contexte et des affirmations sans résultat
  runtime vérifié.
- [x] Campagne de 100 scénarios canoniques exécutée et revue dans
  `artifacts/llm-evaluation/qwen3-0.6b-agents-v2.jsonl` (20 par agent) :
  2 conformes, 24 partiels et 74 échecs. Aucun scénario n'a produit de résultat
  d'outil; 14 réponses sont vides, dont 12 avec `MODEL_UNAVAILABLE`.
- [x] Comparatif Qwen 1.7B réalisé: un smoke de six cas (1 conforme, 3 partiels,
  2 échecs) et un rejeu ciblé `city-01` à 86,2 s, réponse vide et aucun agent
  routé. Les preuves sont dans `qwen3-1.7b-smoke.jsonl` et
  `qwen3-1.7b-city-routing-retest.jsonl`. Qwen 1.7B n'est pas validé pour le
  runtime métier. Qwen 4B n'a pas été lancé: la mémoire libre observée après le
  test 1.7B était d'environ 1,3 Go, contre environ 2,5 Go pour les poids 4B.
- [x] État local observé après les campagnes: aucun modèle n'est chargé et la
  mémoire libre est de 0,66 Go, insuffisante pour relancer raisonnablement
  Qwen 0.6B avec son contexte. `get_settings()` retourne actuellement le
  fournisseur `openrouter` et aucun `ollama_model`; les campagnes locales Qwen
  avaient sélectionné Ollama par variables d'environnement de processus.
- [x] Les appels structurés Ollama transmettent `format=json`; les tests du
  provider couvrent cette option. La validité sémantique des sorties reste
  contrôlée par TESS et ne rend pas Qwen 0.6B ou 1.7B suffisamment fiable.
- [x] Le timeout Ollama actuellement chargé vaut 20 s par appel, alors que les
  anciens parcours complets ont pris 50 à 86 s. Ces durées agrégées ne prouvent
  pas qu'un timeout est la cause des réponses vides. L'évaluateur enregistre
  maintenant le chemin de routage et les durées/fournisseurs de chaque appel;
  un nouveau test avec assez de mémoire est nécessaire pour isoler la cause.
- [x] Le routage perdait les candidats après une seconde compaction du catalogue.
  Le compactor conserve maintenant `routing_agents`; le test de non-régression
  et le registre TESS réel produisent un candidat unique pour ville, marché et
  banque. Une campagne LLM en direct après ce correctif reste à exécuter.
- [ ] Choisir un seul modèle pour le déploiement après comparaison sur les
  parcours métier. Les résultats locaux actuels ne valident aucun des deux
  modèles testés.
- [ ] Configurer le fournisseur choisi dans les variables privées du service.
  Un déploiement Ollama local n'exige pas de clé cloud; ne jamais mettre une clé
  réelle dans Git, le frontend, les prompts ou le chat.
- [ ] Réaliser un appel de fumée depuis l'environnement de déploiement et vérifier le
  fournisseur, le modèle, le délai et le coût rapportés. Aucun appel réel n'a été effectué
  pendant les changements locaux faute de clé fournie.
- [ ] Réussir un parcours autorisé de bout en bout: le test sandbox
  `city-authorized-draft` a authentifié la requête, mais Qwen 0.6B a renvoyé
  `MODEL_UNAVAILABLE`; aucun agent, tool ou brouillon n'a été produit.
- [ ] Rejouer un seul scénario local après libération de mémoire suffisante,
  examiner les durées de chaque appel, puis ajuster le timeout seulement si les
  mesures confirment qu'il est trop court.

Le runtime ne doit pas essayer automatiquement un second fournisseur ou modèle lorsque
le premier échoue. Un échec reste observable et peut produire une réponse hors ligne
limitée; il ne doit pas être présenté comme une action réalisée par l'agent.

`tools/tess_ready_check.py` vérifie le socle séparément du modèle : il signale
`UNAVAILABLE` quand le provider choisi n'a pas ses identifiants, et
`CONFIGURED_NOT_PROBED` quand les paramètres existent mais qu'aucun appel réel
n'a encore été vérifié. Le test réseau/facturé reste explicite via
`tools/check_llm.py --call`.

Le même contrôle affiche maintenant l'état B-ID sans faire d'appel réseau :
`DISABLED` sans client confidentiel, `INVALID` pour une configuration partielle,
ou `CONFIGURED_NOT_PROBED` lorsque les paramètres privés existent. Ce dernier
état ne prouve ni qu'un access token est accepté ni que des scopes métier sont
émis par le client B-ID.

Le bootstrap partage maintenant une seule instance du provider configuré entre le
classifieur, le planificateur et le dialogue final. Le choix du provider/modèle et sa
clé restent à configurer dans l'environnement privé avant le test de fumée réel.

Le dialogue peut demander une deuxième récupération ciblée après avoir reçu une
première vue. Cette reprise couvre les documents, la mémoire de l'utilisateur et
les projections d'état autorisées; elle reste bornée et n'envoie pas toute la
conversation ou tout un document au modèle.
Les brouillons complets et les données collectées d'un dossier sont exclus du
prompt ordinaire; le modèle doit demander la vue `pending_case_summary` pour
recevoir un résumé borné du dossier courant.
Les retours d'outils sont aussi projetés par domaine et plafonnés à trois
résultats par catégorie; un résultat métier ne déclenche plus l'envoi du
catalogue complet des agents et outils.

Le test réel du modèle local est distinct du test de fumée de production : aucun
secret cloud ni canal externe de production n'a été utilisé. Les prompts, réponses
exactes et écarts sont consignés dans
`docs/testing/LLM_RUNTIME_EVALUATION.md` et les fichiers de campagne sous
`artifacts/llm-evaluation/`.

## Identité et autorisations

- [ ] Créer et activer le client confidentiel T.E.S.S. dans B-ID, puis configurer
  `TESS_IDENTITY_OIDC_AUDIENCE`, `TESS_IDENTITY_OIDC_CLIENT_ID` et le secret privé
  `TESS_IDENTITY_OIDC_CLIENT_SECRET` dans l'environnement serveur; définir aussi
  `TESS_ENV=production` dans le déploiement.
- [ ] Vérifier une introspection réelle avec un access token de test et confirmer
  l'issuer, l'audience, le sujet, l'expiration et les scopes renvoyés par B-ID.
- [ ] Configurer et vérifier les scopes applicatifs T.E.S.S. dans B-ID. La
  découverte publique annonce `openid`, `profile` et `email`; ils sont filtrés
  des permissions applicatives. Aucun scope métier T.E.S.S. n'est annoncé dans
  la découverte et il reste à les configurer/tester côté client B-ID.
- [ ] Créer et activer le client B-ID correspondant, avec les callbacks exacts et le
  type de client adapté au backend ou au frontend.
- [ ] Vérifier que les permissions transmises aux agents proviennent de claims B-ID
  validés côté serveur et non d'un champ modifiable par le client.

Le validateur RFC 7662 est présent dans `core/identity/oidc.py` et utilise le
client confidentiel uniquement côté serveur. Il refuse les tokens inactifs,
expirés, d'un issuer différent ou associés à un autre `client_id`. B-ID vérifie
l'audience `b-id` du JWT avant de répondre, mais omet `aud` de sa réponse
d'introspection; TESS ne requiert donc ce claim que lorsqu'un fournisseur le
retourne. Tant que les variables
ci-dessus sont vides, l'authentification B-ID reste désactivée. L'authentification
locale TESS n'est disponible que dans les environnements `development`, `dev`,
`test` et `testing`; un environnement de production sans B-ID refuse login,
refresh et logout et ne valide aucun token local. Dès qu'un client B-ID
confidentiel est configuré, `IdentityService` délègue exclusivement la
validation à B-ID et refuse ses opérations locales de login, refresh et logout;
il ne revient pas aux JWT TESS
ou au stub si l'introspection échoue. Le contrat de réponse a été comparé au
code B-ID local; son fonctionnement depuis l'environnement de déploiement reste
à vérifier avec un jeton réel. Le
login B-ID côté client, la révocation/fin de session B-ID et le mapping des
`sub` B-ID vers les identifiants locaux UUID des fonctionnalités d'identité
TESS restent à intégrer.

Le profil mobile `/identity/me` utilise l'endpoint B-ID UserInfo avec le bearer
déjà authentifié et refuse les claims dont `sub` ne correspond pas à l'utilisateur
courant. Si UserInfo est indisponible ou n'a pas reçu le scope `profile`/`email`,
TESS renvoie les champs absents comme inconnus/vides au lieu de fabriquer un
email local. Ce chemin n'a pas encore été vérifié contre un compte B-ID réel.

La découverte publique interrogée le 2026-12-21 confirme l'issuer
`https://b-id-login.onrender.com`, l'introspection `/oauth/introspect`, la
révocation `/oauth/revoke`, le logout `/oauth/logout`, PKCE S256 et uniquement
les scopes OIDC `openid profile email`. Cette preuve publique ne vérifie pas
un access token ni les scopes métiers du client T.E.S.S.

Le WebSocket `/ws/chat` distingue désormais trois cas : un token validé reprend
les permissions validées par l'identité, une connexion anonyme sans
authentification obligatoire reçoit un profil `guest` sans permission métier,
et les permissions Phase 0 ne sont accordées que si `auth_dev_bypass` est
explicitement activé. Cela ne remplace pas la vérification réelle de B-ID ni
la validation du contrat de scopes en déploiement.

Ne pas désactiver la vérification OIDC, PKCE ou les contrôles de permissions pour faire
passer un test local.

## Connecteurs et données métier

- [ ] Configurer les fournisseurs et identifiants privés des connecteurs nécessaires
  dans l'environnement serveur, notamment les intégrations ville/carte, assistance,
  marketplace et paiement qui seront réellement retenues.
- [ ] Confirmer pour chaque outil son mode `PRODUCTION`, son statut `CONNECTED`, ses
  permissions, son schéma d'entrée et ses exigences de confirmation.
- [ ] Remplacer les adaptateurs mock par des réponses de test provenant des API métier
  autorisées avant d'annoncer une capacité comme opérationnelle.
- [ ] Choisir le premier parcours métier à mettre en production. Les spécifications
  proposent la verticale Ville comme point de départ; ses services externes restent à
  confirmer.

Un outil mock, simulé ou non vérifié ne peut pas produire un succès métier. L'agent doit
demander l'information manquante ou annoncer l'indisponibilité du connecteur.

Le bootstrap complet enregistre les cinq tools locaux de `SupportAgent` via le
Tool Registry : création et lecture de dossier, ajout d'événement, suivi et
recherche RAG. Les handlers reçoivent les services Core injectés; les dossiers
sont filtrés par `user_id` et l'entrée est validée au registre. Les connecteurs
externes restent séparément dépendants de leurs identifiants et de leur mode
réel. `follow_up.create` utilise maintenant une clé d'idempotence persistée
par utilisateur, avec contrainte unique PostgreSQL dans la migration 021. Le
rejeu renvoie le suivi existant et refuse une demande différente sous la même
clé. La migration doit encore être appliquée dans chaque environnement de
base PostgreSQL avant d'activer cette voie; le stockage JSON local conserve
l'idempotence au redémarrage mais ne coordonne pas plusieurs processus.
`case.create` réutilise aussi une clé de tâche pour les retries séquentiels,
et la migration 022 ajoute une contrainte unique partielle par utilisateur
pour les dossiers actifs. Si deux processus tentent la même création, le
perdant relit et retourne le dossier déjà persisté. Avant d'appliquer cette
migration sur une base existante, vérifier qu'elle ne contient pas déjà des
clés actives dupliquées : la migration s'arrête explicitement dans ce cas,
sans fusionner ni supprimer de dossier.

`MarketAgent` a `search_product` lié à `ecommerce.search_products` et
`BankAgent` expose `get_balance` et `payment_status`. Le provider bancaire MOCK
renvoie maintenant `UNAVAILABLE` pour les opérations financières et ne publie
plus de solde, transaction ou paiement synthétique comme vérifié. La connexion
à un provider bancaire réel autorisé reste à configurer avant tout usage métier.
Le connecteur e-commerce adopte aussi un refus fermé : sans URL B-Market
configurée, il ne retourne aucun produit, prix, panier ou commande synthétique,
et `MarketAgent` rapporte `UNAVAILABLE`. Ses tools de lecture exigent
`commerce:read`, conformément au contrat de l'agent; le contrat HTTP B-Market existe,
mais sa configuration et sa réponse réelle restent à vérifier.
Les descriptions des agents canoniques sont limitées aux opérations réellement
déclarées : MarketAgent ne suit pas encore les commandes, CityAgent ne suit pas
les statuts d'intervention et BankAgent n'initie pas de paiement.
Les providers hôpital, université, messagerie et télécom ne déclarent plus
de contacts, horaires, conversations, appels ou messages fictifs comme succès;
ils rapportent `UNAVAILABLE` sans intégration vérifiée.
La vérification finale d'un résultat reste une responsabilité du Core. La
couverture agent/tool est visible dans le résumé du bootstrap.

## Contrats et validation

- [ ] Confirmer que les prompts de référence sous `attached_assets/` et les documents
  Markdown des tests à la racine de `tests/` ont été relus avant chaque intervention.
- [ ] Exécuter la suite de tests du domaine modifié, puis les validations globales prévues
  par `AGENTS.md` avant commit.
- [ ] Vérifier séparément le déploiement Render/Vercel après un éventuel push. Un push
  seul ne prouve pas que le service est opérationnel.

## Redis

Le client `core/cache/redis.py` utilise maintenant `redis.asyncio` pour ouvrir et
vérifier la connexion, sérialiser les valeurs JSON, appliquer le préfixe de clé,
gérer un TTL et fermer proprement le client. Les tests couvrent ces contrats avec
un faux client Redis, sans serveur local. Aucun consommateur applicatif n'est
encore relié à ce cache; l'adresse et la disponibilité Redis de chaque
environnement restent à configurer et vérifier avant usage en déploiement.
