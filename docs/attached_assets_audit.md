# Audit attached_assets — catalogue fonctionnalités TESS

> Généré le 2026-08-13 à partir de l'intégralité des fichiers `attached_assets/` (5 documents),
> croisé avec `agents.md`, `docs/architecture.md` et l'état du registre `agents/`.

## Sources analysées

| Fichier | Contenu principal |
|---------|-------------------|
| `Pasted--TESS-MASTER-ARCHITECTURE-ENGINEERING-SPECIFICATION-BUI_*.txt` | Spec master 167 sections — architecture, phases, agents, workers, sécurité |
| `Pasted-Oui-Et-surtout-je-comprends-maintenant-que-TESS-n-est-p_*.txt` | Vision plateforme urbaine, écosystème agents, TESS City/Live/Edge |
| `Pasted-Oui-Et-pour-obtenir-exactement-ce-que-tu-imagines-je-ne_*.txt` | TESS GeoIntelligence — cartographie Goma, géolocalisation visuelle |
| `Pasted-Oui-L-on-arrive-au-vrai-c-ur-de-TESS-pas-simplement-plu_*.txt` | Orchestration, juridique RDC, capability matching, Agent OS |
| `Pasted-Oui-Pour-TESS-il-faut-arr-ter-de-penser-une-application_*.txt` | Plan 12 mois, modular monolith, catalogue agents/workers |

---

## 1. Vision et principes fondateurs

| ID | Fonctionnalité | Priorité | Phase | Source |
|----|----------------|----------|-------|--------|
| V-01 | Plateforme IA distribuée (non chatbot monolithique) | P0 | 0 | Master §0 |
| V-02 | Pipeline nominal : Compréhension → Contexte → Risque → Plan → Agents → Tools → Vérification → Audit | P0 | 0 | Master §1 |
| V-03 | Système de Mission (P0–P4) avec états CREATED→COMPLETED/FAILED | P0 | 1 | Master §13 |
| V-04 | Distinction Agent / Tool / Worker / Service / Integration | P0 | 0 | Master §22 |
| V-05 | Capability matching (pas de if/else par intent) | P0 | 2 | Master §18 |
| V-06 | Confirmé / Estimé / Inconnu pour toute réponse | P0 | 2 | Vision §11 |
| V-07 | Human-in-the-loop et handoff AI → Humain | P0 | 2 | Master §71 |
| V-08 | Zero Trust + moindre privilège + defense in depth | P0 | 0 | Master §56 |
| V-09 | MOCK / SANDBOX / PRODUCTION par intégration | P0 | 0 | Master §150 |
| V-10 | Aucune fausse confirmation (paiement, urgence, appel) | P0 | 0 | Master §149 |

---

## 2. Applications (`apps/`)

| ID | Application | Fonctions clés | Priorité | Phase |
|----|-------------|----------------|----------|-------|
| APP-01 | TESS Mobile | Auth, conversation, voix, TessSheet, carte, missions, offline | P1 | 1–9 |
| APP-02 | TESS Web | Portail utilisateurs, entreprises, institutions | P2 | 3 |
| APP-03 | TESS Admin | Users, agents, tools, policies, missions, coûts IA | P1 | 3 |
| APP-04 | TESS Operator | Handoff humain, reprise mission, contexte autorisé | P1 | 3 |
| APP-05 | TESS Mapper | Collecte terrain GPS, routes, bâtiments, alias locaux | P1 | 5 |
| APP-06 | TESS Control | Centre opérationnel ville, mur d'événements | P3 | 11 |
| APP-07 | TESS Business / Institution / Developer | B2B, API publique, Skill Store | P3 | 10+ |

---

## 3. TESS Core et services

| ID | Composant | Rôle | Priorité | État code |
|----|-----------|------|----------|-----------|
| CORE-01 | API Gateway | Point d'entrée `/api/v1/*` | P0 | Stub |
| CORE-02 | Orchestrator | Intent, planning, routing, verification | P0 | Partiel |
| CORE-03 | Agent Registry | Découverte par capability | P0 | Implémenté |
| CORE-04 | Tool Registry | Schémas, risque, confirmation | P0 | Implémenté |
| CORE-05 | Policy Engine | RBAC + ABAC | P0 | Partiel |
| CORE-06 | Permission Engine | Least privilege par agent | P0 | Partiel |
| CORE-07 | Mission / Task System | Missions complexes, DAG tâches | P0 | Partiel |
| CORE-08 | Context Engine | User, screen, conversation, geo | P0 | Stub core |
| CORE-09 | Memory Store | Session / mission / org / city | P1 | Stub core |
| CORE-10 | Event Bus | Événements versionnés, correlation_id | P0 | Implémenté |
| CORE-11 | Audit Service | WHO/WHAT/WHEN/WHY sans secrets | P0 | Partiel |
| CORE-12 | Identity / OAuth | Sessions, MFA, devices, consents | P0 | Partiel ORM |
| CORE-13 | Organization Service | Hôpitaux, écoles, entreprises, urgences | P1 | ORM |
| CORE-14 | AI Gateway | Model router, coûts, safety filters | P1 | Planifié |
| CORE-15 | Failure Manager | Timeout, circuit breaker, DLQ | P1 | Planifié |
| CORE-16 | Human Escalation | Matrice urgence / juridique / incertitude | P1 | Planifié |

---

## 4. Pipeline orchestrateur (obligatoire)

1. Speech/Text/Image Processing  
2. Intent Detection  
3. Entity Extraction  
4. Context Retrieval  
5. Risk Classification  
6. Capability Discovery  
7. Agent Selection  
8. Plan Generation  
9. Policy Evaluation  
10. Permission Evaluation  
11. Approval if required  
12. Task Execution  
13. Result Verification  
14. Mission Update  
15. User Response  
16. Audit  

---

## 5. Domaines fonctionnels catalogués

### 5.1 Urgence & sécurité

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Triage incendie / accident / danger | EmergencyAgent, FireAgent | P0 |
| Triage médical, orientation hôpital | MedicalAgent, LocationAgent | P0 |
| Communication services urgence | CommunicationAgent, CrisisCommunicationAgent | P0 |
| Liaison police | PoliceLiaisonAgent | P0 |
| Catastrophes naturelles | DisasterAgent | P1 |
| Détection risque / safety | SafetyAgent | P0 |
| Signalement abus / violence | Legal + Safety + Communication | P1 |

### 5.2 Géo-intelligence Goma

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Knowledge graph spatial | GeoKnowledgeAgent, LocalKnowledgeAgent | P1 |
| Résolution adresses / alias | AddressAgent, LocalNameAgent | P1 |
| Navigation / ETA / trafic | NavigationAgent, TrafficAgent, MobilityAgent | P1 |
| Géolocalisation photo | VisualGeolocationAgent | P2 |
| Vérification / confiance geo | GeoVerificationAgent | P1 |
| Mise à jour carte terrain | MapUpdateAgent, TESS Mapper | P1 |
| Privacy geo | GeoPrivacyAgent | P0 |
| Recherche lieux en langage naturel | PlaceSearchAgent | P2 |
| Couches : terrain, routes, bâtiments, lieux, temporal | Geo Platform workers | P2 |

### 5.3 Juridique RDC

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Triage juridique | LegalTriageAgent | P1 |
| RAG Constitution / lois versionnées | LegalKnowledgeAgent, LegalResearchAgent | P1 |
| Analyse documents | LegalDocumentAgent | P2 |
| Procédures | LegalProcedureAgent | P2 |
| Mise en relation avocat | LawyerMatchingAgent | P2 |
| Communications supervisées | LegalCommunicationAgent | P2 |
| Signalement / plainte | ComplaintAgent, CaseManagementAgent | P1 |

### 5.4 Éducation & emploi

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Université / école / étudiant | UniversityAgent, SchoolAgent, StudentAgent, AcademicAgent | P2 |
| Offres emploi / matching | EmploymentAgent, RecruitmentAgent | P2 |
| Profils travailleur / employeur | WorkerAgent, EmployerAgent | P3 |

### 5.5 Finance & commerce

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Recherche produit / panier | CommerceAgent, ProductSearchAgent, OrderAgent | P2 |
| Paiement sécurisé (sans PIN IA) | BankingAgent, PaymentAgent | P2 |
| Analyse dépenses | FinancialAnalysisAgent, FraudDetectionAgent | P3 |

### 5.6 Maison & IoT

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Device Registry | DeviceAgent | P2 |
| Contrôle domotique autorisé | HomeAgent, IoTAgent | P2 |

### 5.7 Communication & voix

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| SMS / push / email | NotificationAgent, MessagingAgent | P1 |
| Appels supervisés / handoff | CallAgent | P1 |
| Traduction | TranslationAgent | P2 |
| Wake word / TessSheet / STT-TTS | Voice Service + MobileAgent | P2 |

### 5.8 Ville, live, edge, drones

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Intelligence urbaine agrégée | TrafficAgent, InfrastructureAgent, WeatherAgent | P3 |
| TESS Live (vidéo autorisée) | TESSLiveAgent | P3 |
| TESS Edge (offline/sync) | EdgeAgent | P2 |
| Drones inspection / carto | DroneAgent | P3 |
| Analytics opérationnel | AnalyticsAgent | P3 |

### 5.9 Secteurs métier additionnels

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Agriculture locale | AgricultureAgent | P3 |
| Transport public | TransportAgent | P2 |
| Services publics / admin | GovernmentAgent | P2 |
| Tourisme Goma | TourismAgent | P3 |
| Documents OCR / extraction | DocumentAgent | P2 |
| Actualités locales sourcées | NewsAgent | P4 |
| Accessibilité UI | AccessibilityAgent | P3 |
| Services entreprises B2B | BusinessAgent | P3 |

### 5.10 Plateforme & meta

| Fonctionnalité | Agents attendus | Priorité |
|----------------|-----------------|----------|
| Conversation / clarification | ConversationAgent | P1 |
| Policy / Verification | PolicyAgent, VerificationAgent | P0 |
| Identité / KYC | IdentityAgent | P0 |
| Enrichissement specs agents | DetailAgent | P4 |
| TESS Connect / Skills / Developer API | Platform services | P3 |

---

## 6. Workers catalogués (35+)

NotificationWorker, EmailWorker, SMSWorker, CallWorker, TranscriptionWorker, OCRWorker, DocumentWorker, EmbeddingWorker, IndexingWorker, GeospatialWorker, SynchronizationWorker, MediaWorker, VideoWorker, AuditWorker, CleanupWorker, ScheduledWorker, MonitoringWorker, LegalIndexWorker, MapImportWorker, OSMSyncWorker, BuildingDetectionWorker, ChangeDetectionWorker, ContributionValidationWorker, etc.

---

## 7. Intégrations externes

Banking, E-commerce, Maps/OSM, University, Hospital, Emergency, Telecom, IoT, Government — chacune avec états CONNECTED/SANDBOX/DISCONNECTED/DEGRADED.

---

## 8. Data platform

PostgreSQL (9 schémas, 38 tables), Redis, Object Storage, Search, Vector, PostGIS — séparation mémoires User / Bank / University / City / Legal.

---

## 9. État agents — comparaison

### 9.1 Agents implémentés (Phase 0 Python)

**Core (6)** : reasoning, planning, context, memory, security, audit  

**Urgence (6)** : emergency, fire, medical, location, communication, crisis-communication  

**Domaines (44 via `agents/index.py`)** :
- ville (7), education (5), commerce (5), maison (4), finance (4), juridique (4), communication (5)
- **NOUVEAU** : agriculture, transport, government, tourism, analytics, live, edge, drone, platform/detail, mobile

**Ancien total du bootstrap legacy : 56 agents**

Au moment de cet audit, le runtime de production exposait quatre agents
canoniques. ADR-018 a ensuite ajouté `call-agent` pour l'orchestration des appels
confirmés; le runtime actuel en expose cinq. Les chiffres historiques ci-dessous
décrivent uniquement les modules de compatibilité et ne constituent pas le
contrat runtime actuel.

### 9.2 Agents manquants — specs YAML générées (`agents/specs/`)

41 fichiers spec pour agents non encore implémentés ou partiellement couverts :

| Spec | Domaine | Priorité | Implémenté |
|------|---------|----------|------------|
| agriculture-agent | agriculture | P3 | ✅ |
| transport-agent | transport | P2 | ✅ |
| government-agent | government | P2 | ✅ |
| tourism-agent | tourism | P3 | ✅ |
| analytics-agent | analytics | P3 | ✅ |
| tess-live-agent | live | P1 | ✅ |
| edge-agent | edge | P2 | ✅ |
| drone-agent | drone | P1 | ✅ |
| detail-agent | platform | P4 | ✅ |
| conversation-agent | conversation | P4 | spec |
| policy-agent | platform | P0 | spec |
| verification-agent | platform | P0 | spec |
| identity-agent | identity | P0 | spec |
| safety-agent | safety | P0 | spec |
| police-liaison-agent | emergency | P0 | spec |
| disaster-agent | emergency | P0 | spec |
| navigation-agent | geo | P2 | spec |
| address-agent | geo | P2 | spec |
| place-search-agent | geo | P3 | spec |
| visual-geolocation-agent | geo | P2 | spec |
| local-name-agent | geo | P3 | spec (partiel: local-knowledge) |
| geo-verification-agent | geo | P2 | spec |
| map-update-agent | geo | P3 | spec |
| geo-privacy-agent | geo | P0 | spec |
| geo-knowledge-agent | geo | P2 | spec (partiel: local-knowledge) |
| legal-triage-agent | juridique | P1 | spec |
| legal-knowledge-agent | juridique | P2 | spec |
| legal-document-agent | juridique | P2 | spec |
| legal-procedure-agent | juridique | P2 | spec |
| legal-research-agent | juridique | P3 | spec |
| lawyer-matching-agent | juridique | P2 | spec |
| legal-communication-agent | juridique | P2 | spec |
| employment-agent | employment | P2 | spec |
| recruitment-agent | employment | P2 | spec |
| worker-agent | employment | P3 | spec |
| employer-agent | employment | P3 | spec |
| financial-analysis-agent | finance | P3 | spec |
| document-agent | document | P3 | spec |
| accessibility-agent | accessibility | P3 | spec |
| news-agent | news | P4 | spec |
| business-agent | business | P3 | spec |

### 9.3 Agents couverts partiellement par l'existant

| Agent spec | Couvert par |
|------------|-------------|
| geo-knowledge-agent | local-knowledge-agent, mapping-agent |
| navigation-agent | mobility-agent, traffic-agent |
| legal-triage-agent | legal-agent (monolithique Phase 0) |
| verification-agent | audit-agent, security-agent (partiel) |

---

## 10. Livrables de cette mission

| Livrable | Chemin |
|----------|--------|
| Audit catalogue | `docs/attached_assets_audit.md` |
| Specs agents manquants | `agents/specs/*.yaml` (41 fichiers) |
| Agents Phase 0 créés | `agents/agriculture/`, `transport/`, `government/`, `tourism/`, `analytics/`, `live/`, `edge/`, `drone/`, `platform/` |
| DetailAgent (enrichissement specs) | `agents/platform/detail_agent.py` |
| Bootstrap legacy | `agents/bootstrap.py` → `bootstrap_all_agents()` conserve les anciens modules |

---

## 11. Prochaines étapes recommandées

1. **P0** — Implémenter PolicyAgent, VerificationAgent, SafetyAgent, IdentityAgent  
2. **P1** — Spécialiser juridique (LegalTriage + LegalKnowledge + RAG Constitution RDC)  
3. **P1** — Geo stack : NavigationAgent, VisualGeolocationAgent, GeoPrivacyAgent  
4. **P2** — Employment network + TransportAgent intégration réelle  
5. **P3** — TESSLiveAgent + DroneAgent avec gouvernance caméra/drone  

---

*Fin de l'audit — aligné sur `agents.md` Phase 0 : stubs sans logique métier avancée ni fausses confirmations.*
