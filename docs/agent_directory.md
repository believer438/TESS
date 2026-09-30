# Annuaire des agents TESS

Annuaire généré à partir de `agents/manifests/registry.json` (**62 agents**).  
Regénérer : `PYTHONPATH=. python tools/generate_manifests.py`

---

## Core / Platform (7)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `reasoning-agent` | ReasoningAgent | Analyse sémantique, inférence, décomposition problème | LOW |
| `planning-agent` | PlanningAgent | Plans d'exécution, DAG de tâches | LOW |
| `context-agent` | ContextAgent | Assemblage contexte (conversation, écran, mission) | LOW |
| `memory-agent` | MemoryAgent | Mémoires utilisateur / mission / organisation | MEDIUM |
| `security-agent` | SecurityAgent | Évaluation risque, blocages sécurité | MEDIUM |
| `audit-agent` | AuditAgent | Journalisation actions sensibles | LOW |
| `detail-agent` | DetailAgent | Enrichissement specs YAML agents | LOW |

---

## Urgence & Sécurité (7)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `emergency-agent` | Emergency Agent | **Orchestrateur urgence** — workflows fire/medical | CRITICAL |
| `fire-agent` | FireAgent | Classification incendie, alerte pompiers | CRITICAL |
| `medical-agent` | MedicalAgent | Triage médical, ambulance, hôpitaux | CRITICAL |
| `location-agent` | LocationAgent | Localisation incident (consentement) | LOW |
| `communication-agent` | CommunicationAgent | Notifications urgence | HIGH |
| `crisis-communication-agent` | CrisisCommunicationAgent | Diffusion alertes crise | CRITICAL |

Workflows : `fire_incident`, `medical_emergency` (voir `agents/emergency/workflows/`).

---

## Geo / Ville (7)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `ville-orchestrator` | VilleOrchestrator | **Orchestrateur ville** — routage geo | MEDIUM |
| `traffic-agent` | TrafficAgent | Trafic, embouteillages, incidents routiers | MEDIUM |
| `mobility-agent` | MobilityAgent | Mobilité urbaine, itinéraires | MEDIUM |
| `mapping-agent` | MappingAgent | Cartographie, géocodage | LOW |
| `local-knowledge-agent` | LocalKnowledgeAgent | Connaissance locale Goma, alias | MEDIUM |
| `infrastructure-agent` | InfrastructureAgent | Infrastructures urbaines | LOW |
| `weather-agent` | WeatherAgent | Météo locale | LOW |

---

## Voice / Communication (5)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `communication-orchestrator` | CommunicationOrchestrator | Routage canaux communication | MEDIUM |
| `call-agent` | CallAgent | Appels vocaux supervisés | HIGH |
| `messaging-agent` | MessagingAgent | SMS, messagerie | HIGH |
| `translation-agent` | TranslationAgent | Traduction multilingue | LOW |
| `notification-agent` | NotificationAgent | Push, alertes in-app | MEDIUM |

---

## Education (5)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `education-orchestrator` | EducationOrchestrator | Routage éducation | MEDIUM |
| `university-agent` | UniversityAgent | Universités, inscriptions, examens | MEDIUM |
| `school-agent` | SchoolAgent | Écoles, horaires | LOW |
| `student-agent` | StudentAgent | Espace étudiant | MEDIUM |
| `academic-agent` | AcademicAgent | Cours, calendrier académique | LOW |

---

## Commerce (5)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `commerce-orchestrator` | CommerceOrchestrator | Routage e-commerce | MEDIUM |
| `marketplace-agent` | MarketplaceAgent | Catalogue marketplace | LOW |
| `product-search-agent` | ProductSearchAgent | Recherche produits | LOW |
| `order-agent` | OrderAgent | Panier et commandes (sans paiement auto) | HIGH |
| `delivery-agent` | DeliveryAgent | Suivi livraison | LOW |

---

## Integrations / Finance (4)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `finance-orchestrator` | FinanceOrchestrator | Routage finance | HIGH |
| `banking-agent` | BankingAgent | Solde, transactions (lecture) | MEDIUM |
| `payment-agent` | PaymentAgent | Demandes paiement — Policy + confirmation | CRITICAL |
| `fraud-detection-agent` | FraudDetectionAgent | Détection anomalies financières | HIGH |

---

## Juridique (4)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `juridique-orchestrator` | JuridiqueOrchestrator | Routage juridique RDC | HIGH |
| `legal-agent` | LegalAgent | Information juridique générale | HIGH |
| `complaint-agent` | ComplaintAgent | Signalements, abus | HIGH |
| `case-management-agent` | CaseManagementAgent | Suivi dossiers | HIGH |

Specs Phase 2+ : `legal-triage-agent`, `legal-knowledge-agent`, etc. (`agents/specs/`).

---

## Home / IoT (4)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `maison-orchestrator` | MaisonOrchestrator | Routage domotique | MEDIUM |
| `home-agent` | HomeAgent | Contrôle maison (lumières, etc.) | MEDIUM |
| `iot-agent` | IoTAgent | Passerelle IoT | MEDIUM |
| `device-agent` | DeviceAgent | Registre appareils | LOW |

---

## Mobile (1)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `mobile-agent` | MobileAgent | TessSheet, routage UI mobile | LOW |

---

## Security / Infra — SRE (6)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `surveillance-orchestrator` | SurveillanceOrchestrator | Coordination monitoring | LOW |
| `health-monitor-agent` | HealthMonitorAgent | Santé agents (load, latency, errors) | LOW |
| `system-monitor-agent` | SystemMonitorAgent | Santé services infrastructure | LOW |
| `mission-monitor-agent` | MissionMonitorAgent | Suivi missions actives | LOW |
| `security-monitor-agent` | SecurityMonitorAgent | Événements sécurité suspects | MEDIUM |
| `watchdog-agent` | WatchdogAgent | Détection boucles, timeouts | LOW |

---

## City Intelligence (3)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `tess-live-agent` | TessLiveAgent | Flux vidéo autorisés, détection événements | HIGH |
| `edge-agent` | EdgeAgent | Traitement edge / mode dégradé | MEDIUM |
| `drone-agent` | DroneAgent | Drones autorisés (inspection, carto) | HIGH |

---

## Domain Experts (4)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `agriculture-agent` | AgricultureAgent | Conseils agricoles Goma | LOW |
| `transport-agent` | TransportAgent | Transport public, bus | LOW |
| `government-agent` | GovernmentAgent | Services publics, administrations | MEDIUM |
| `tourism-agent` | TourismAgent | Tourisme local | LOW |

---

## QA / Evaluation (1)

| ID | Nom | Rôle | Risque |
|----|-----|------|--------|
| `analytics-agent` | AnalyticsAgent | Analytics plateforme, tendances | LOW |

---

## Index par manifest

Chaque agent possède un fichier : `agents/manifests/<id>.yaml`

Champs standard du manifest (spec §129–130) :

- `id`, `name`, `domain`, `team`, `squad_id`
- `permissions`, `tools`, `can`, `cannot`
- `dependencies`, `workflows`
- `risk_level`, `capabilities`, `keywords`
- `health_endpoint`, `execution_endpoint`

## Agents planifiés (specs sans implémentation)

Voir `agents/specs/` — ex. `conversation-agent`, `navigation-agent`, `legal-triage-agent`, `visual-geolocation-agent`, etc.

Ces agents auront leur manifest généré automatiquement dès enregistrement dans `agents/index.py`.
