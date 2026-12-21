# Audit et plan de migration des agents TESS

## Conclusion de l'audit

Le texte de conception demande de migrer progressivement les agents, avec une responsabilité, des tools, des permissions, une mémoire, des limites et une vérification propres à chaque domaine.

Dans l'état du dépôt au 24 septembre 2026 :

- le bootstrap de production enregistre exactement quatre agents métier ;
- les anciens agents restent uniquement comme modules de compatibilité pendant
  la migration et ne sont pas activés par ``bootstrap_tess`` ;
- 33 agents utilisent encore directement `create_agent_stub` ;
- `product-search-agent` a déjà été converti en agent métier réel branché sur `ToolRegistry → ConnectService` ;
- plusieurs agents non issus de la factory sont fonctionnels mais utilisent encore des données mock ou locales ;
- le noyau Core (raisonnement, planification, sécurité, mémoire, contexte et audit) est exécutable ;
- le Secure Agent Bus est maintenant branché au bootstrap de l'orchestrateur ;
- l'AI Gateway est utilisée par la classification d'intention, avec un fallback heuristique explicitement signalé.

Le chiffre de 45 du document était donc une estimation architecturale. Le code réel contient 35 `StubAgent` identifiables, auxquels s'ajoutent des providers et services stub-like.

## Liste exacte des 35 StubAgent restants

| Domaine | Agent | Responsabilité actuelle déclarée | Niveau actuel |
|---|---|---|---|
| Agriculture | `agriculture-agent` | calendrier des cultures, météo agricole, sol, prix marché | stub |
| Analytics | `analytics-agent` | lecture et agrégation de données analytiques | stub |
| Commerce | `delivery-agent` | suivi de livraison, délais, points de retrait | stub |
| Commerce | `marketplace-agent` | vendeurs, catégories, vitrines et recherche marketplace | stub |
| Commerce | `order-agent` | préparation et suivi de commandes sans paiement | stub |
| Communication | `call-agent` | préparation et suivi d'appels vocaux | stub |
| Communication | `messaging-agent` | SMS, chat et messagerie multicanal | stub |
| Communication | `notification-agent` | notifications push, email et alertes | stub |
| Communication | `translation-agent` | traduction français, swahili, lingala et anglais | stub |
| Drone | `drone-agent` | missions, télémétrie et inspection drone | stub |
| Edge | `edge-agent` | exécution locale, synchronisation offline-first | stub |
| Éducation | `academic-agent` | cours, programmes, examens et calendrier | stub |
| Éducation | `school-agent` | écoles, horaires, inscriptions et orientation | stub |
| Éducation | `student-agent` | bourses, logement, associations et ressources | stub |
| Éducation | `university-agent` | programmes, inscriptions et administration universitaire | stub |
| Finance | `banking-agent` | soldes, transactions et historique bancaire | stub/mock |
| Finance | `fraud-detection-agent` | analyse de fraude, alertes et blocage préventif | stub |
| Finance | `payment-agent` | demandes de paiement et statut | stub |
| Gouvernement | `government-agent` | services et institutions administratives | stub |
| Juridique | `case-management-agent` | dossiers, échéances et documents juridiques | stub |
| Juridique | `complaint-agent` | signalements, plaintes et orientation | stub |
| Juridique | `legal-agent` | orientation juridique et recherche de droit | stub |
| Live | `tess-live-agent` | flux vidéo et détection d'événements | stub |
| Maison | `device-agent` | inventaire et permissions des appareils | stub |
| Maison | `home-agent` | scènes, état du foyer et contrôle domotique | stub |
| Maison | `iot-agent` | hubs, protocoles et connectivité IoT | stub |
| Mobile | `mobile-agent` | orchestration des capacités mobiles | stub |
| Tourisme | `tourism-agent` | lieux, hôtels, activités et guide local | stub |
| Transport | `transport-agent` | recherche, suivi et réservation de transport | stub |
| Ville | `infrastructure-agent` | infrastructures et signalement urbain | stub |
| Ville | `mobility-agent` | transport public, vélo, parking et multimodal | stub |
| Ville | `traffic-agent` | trafic, incidents et itinéraires alternatifs | stub |
| Ville | `weather-agent` | météo actuelle, prévisions et alertes | stub |

## Agents déjà non-stub ou partiellement réels

- Core : `reasoning-agent`, `planning-agent`, `context-agent`, `memory-agent`, `security-agent`, `audit-agent`.
- Urgence : `fire-agent`, `emergency-agent`, `communication-agent`, `crisis-communication-agent`, `medical-agent`, `location-agent` ; plusieurs réponses utilisent encore des fixtures locales.
- Surveillance : health, mission, security, system et watchdog ; la disponibilité réelle des bases/providers doit encore remplacer les indicateurs mock.
- Orchestration : `TessOrchestrator`, `PlanningAgent`, `WorkflowEngine`, `ActionGate`, `PolicyEngine`, `SupervisorAgent`.
- Commerce : `product-search-agent` est le premier agent métier migré. Sans URL B-Market configurée, le connecteur ne fournit aucun produit synthétique et l'agent rapporte `UNAVAILABLE`. L'adaptateur HTTP existe, mais la connexion B-Market réelle reste à configurer et à vérifier.
- Ville : `local-knowledge-agent` et `mapping-agent` sont désormais des agents lecture seule branchés sur `CityKnowledgeService` et le graphe local Goma. Ils exposent la provenance, la confiance et le mode `PHASE0_SEED` ; aucune donnée externe n'est inventée.

## Services stub-like à traiter en parallèle

- `HeuristicLLMProvider` : fallback local, acceptable en développement mais pas une compréhension LLM de production.
- `StubSTTProvider` et `StubTTSProvider` : voix non connectée.
- `VisionAgent` : analyse visuelle non connectée à un provider réel.
- `PgVectorStore` : fallback mémoire lorsque pgvector n'est pas disponible.
- identité API : repli mémoire lorsque la base/auth réelle n'est pas disponible.
- plusieurs connecteurs (`ecommerce`, banking, telecom, university, etc.) : contrats et résilience présents, providers encore mock.

## Ordre de migration retenu

### Phase A — groupe cognitif contrôlé

1. Orchestrateur : déjà structuré ; terminer son plan dynamique, budgets, vérification et statut de mode.
2. Research Agent : recherche web et documents, sources obligatoires, aucune écriture.
3. Analysis Agent : comparaison et synthèse de données avec sorties structurées.
4. Verification Agent : validation des preuves, cohérence et critères PASS/FAIL.
5. Memory Agent : scopes global/projet/tâche/agent/utilisateur, provenance, expiration et isolation.
6. Security/Policy Agent : compléter les décisions d'outils et l'escalade humaine.

### Phase B — agents de développement isolés

7. Testing Agent : exécution de tests uniquement dans une sandbox bornée.
8. Code Review Agent : lecture seule, analyse de diff et risques.
9. Coding Agent : après sandbox validée, écritures limitées aux chemins autorisés et validation humaine pour les changements persistants.
10. Debugging Agent : reproduction, logs filtrés et proposition de correctif sans accès aux secrets.

### Phase C — domaine en lecture seule

11. `weather-agent`, `traffic-agent`, `mobility-agent`.
12. `university-agent`, `school-agent`, `academic-agent`, `student-agent`.
13. `marketplace-agent`, `delivery-agent`, `analytics-agent`, `tourism-agent`.

### Phase D — domaines à effets externes

14. `banking-agent`, `fraud-detection-agent`, `payment-agent`.
15. `home-agent`, `device-agent`, `iot-agent`, `transport-agent`.
16. `messaging-agent`, `call-agent`, `notification-agent`, `translation-agent`.
17. `complaint-agent`, `legal-agent`, `case-management-agent`, `government-agent`.
18. `drone-agent`, `tess-live-agent`, `edge-agent`, `infrastructure-agent`, `agriculture-agent`.

Chaque migration d'agent doit produire : contrat d'entrée/sortie, handler réel, tools autorisés, policy, scope mémoire, limite de temps, niveau d'autonomie, audit, tests unitaires et test d'intégration orchestrateur.

## Interfaces conservées

- `BaseAgent` et `AgentHandleInput/AgentHandleResult` restent le contrat agent.
- `ToolRegistry` reste l'unique frontière agent → connecteur.
- `ActionGate`, `PolicyEngine` et `PermissionEngine` restent obligatoires.
- `AsyncEventBus` reste le bus de domaine ; le `AgentCommunicationBus` utilise le Secure Agent Bus au bootstrap.
- `AIGateway` reste la façade unique des modèles.

## Règle de migration

Un agent n'est déclaré « réel » que s'il exécute une responsabilité vérifiable et retourne l'état du provider (`PRODUCTION`, `SANDBOX`, `MOCK` ou `UNAVAILABLE`). Un manifest, une réponse générique ou un test de présence ne suffisent pas.
