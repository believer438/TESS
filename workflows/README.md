# Workflows TESS

Définitions de scénarios opérationnels en YAML. Chaque workflow déclare :

- **triggers** : mots-clés et niveau de risque
- **agents** : rôles (primary, coordinator, support, etc.)
- **steps** : séquence d'actions avec timeouts et conditions
- **policies** : règles de sécurité applicables
- **audit** : obligation de traçabilité

## Workflows disponibles

| Fichier | Domaine | Priorité |
|---------|---------|----------|
| `fire_incident.yaml` | emergency | P0 |
| `medical_emergency.yaml` | medical | P0 |
| `traffic_query.yaml` | traffic | P2 |
| `abuse_report.yaml` | legal | P1 |
| `navigation.yaml` | mapping | P3 |
| `home_automation.yaml` | home | P3 |
| `banking_query.yaml` | banking | P2 |

## Format

Les workflows sont consommés par le Mission System et l'Orchestrator.
En Phase 0, ils servent de contrat documenté ; l'exécution automatique
sera branchée en Phase 1.
