# Squad Urgence & Sécurité

**Squad ID :** `SQUAD_EMERGENCY`  
**Mission :** Détecter, classifier et coordonner les situations P0/P1 (incendie, médical, crise).

## Agents

| Agent | Rôle |
|-------|------|
| `emergency-agent` | **Lead** — orchestrateur, workflows |
| `fire-agent` | Incendie, alerte pompiers |
| `medical-agent` | Triage, ambulance, hôpitaux |
| `location-agent` | Géolocalisation incident |
| `communication-agent` | Notifications utilisateur |
| `crisis-communication-agent` | Alertes crise multi-canal |

## Workflows

- `fire_incident` — classify → locate → alert → notify → audit
- `medical_emergency` — triage → locate → hospital search → communicate

Fichiers : `agents/emergency/workflows/`

## Contraintes

- Ne **jamais** simuler « pompiers contactés » sans confirmation integration
- Confirmation obligatoire pour alertes externes
- Escalade opérateur humain si service indisponible
