# TESS — Organigramme agents (entreprise)

TESS est structurée comme une **organisation d'agents spécialisés**, pas comme un chatbot monolithique. Chaque agent possède un contrat (`AgentDefinition`), un manifest YAML et appartient à une **squad** (équipe produit).

## Vue d'ensemble

| Squad | Domaines | Agents | Rôle |
|-------|----------|--------|------|
| [Core / Platform](core-platform.md) | `core`, `platform` | 7 | Raisonnement, planification, contexte, sécurité, audit, specs |
| [Urgence & Sécurité](urgence-securite.md) | `emergency`, `medical` | 7 | Incendie, médical, localisation, crise |
| [Geo / Ville](geo-ville.md) | `ville` | 7 | Trafic, cartographie, connaissance locale Goma |
| [Voice / Communication](communication.md) | `communication` | 5 | Appels, SMS, notifications, traduction |
| [Education](education.md) | `education` | 5 | Université, école, étudiants |
| [Commerce](commerce.md) | `commerce` | 5 | Marketplace, recherche, commandes |
| [Integrations / Finance](finance.md) | `finance` | 4 | Banque, paiement, fraude |
| [Juridique](juridique.md) | `juridique` | 4 | Droit RDC, plaintes, dossiers |
| [Home / IoT](maison.md) | `maison` | 4 | Domotique, appareils |
| [Mobile](mobile.md) | `mobile` | 1 | TessSheet, UI mobile |
| [Security / Infra (SRE)](surveillance.md) | `surveillance` | 6 | Monitoring agents, missions, watchdog |
| [City Intelligence](city-intelligence.md) | `live`, `edge`, `drone` | 3 | Vidéo live, edge, drones |
| [Domain Experts](domain-experts.md) | `agriculture`, `transport`, `government`, `tourism` | 4 | Domaines métier étendus |
| [QA / Evaluation](qa-evaluation.md) | `analytics` | 1 | Analytics plateforme |

**Total implémenté : 62 agents** (manifests dans `agents/manifests/`).

## Chaîne de commande

```text
Utilisateur / Opérateur
        │
        ▼
   TESS Orchestrator (core)
        │
   ┌────┴────┬────────────┬──────────────┐
   ▼         ▼            ▼              ▼
Policy    Permission   Agent Registry   Audit
Engine    Engine
        │
   Mini-orchestrateurs domaine (*-orchestrator, emergency-agent)
        │
   Agents spécialisés
        │
   Tool Registry → Integrations externes
```

## Règles organisationnelles

1. **Un agent = une responsabilité** — pas de « super-agent » multi-domaines.
2. **Least privilege** — permissions et tools déclarés dans le manifest ; revue sécurité avant activation prod.
3. **Orchestrateur domaine** — route les intentions vers le spécialiste ; ne remplace pas le Core.
4. **Pas d'accès DB externe direct** — Agent → Tool → Integration → API externe.
5. **Human-in-the-loop** — urgence P0, juridique complexe, paiements : escalade humaine documentée.

## Documents liés

- [Organigramme visuel (Mermaid)](org-chart.md)
- [Annuaire complet](../agent_directory.md)
- [Roadmap phases 1–5](../roadmap.md)
- [Onboarding nouvel agent](../onboarding-new-agent.md)
- [Manifests](../../agents/manifests/registry.json)
