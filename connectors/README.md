# Connectors TESS

Adaptateurs vers systèmes externes. Chaque connector declare un mode explicite :

- **MOCK** — fixture locale de développement; elle ne prouve pas qu'une donnée métier externe est réelle
- **SANDBOX** — fournisseur de test
- **PRODUCTION** — accès réel (interdit Phase 0)

Les agents n'accèdent jamais directement aux connectors. Ils passent par des **tools** enregistrés dans le Tool Registry.

## Architecture Python (`connectors/`)

```
connectors/
├── base.py              # Interface Provider + ResilientConnector (primary/secondary/fallback)
├── registry.py          # Registre central
├── maps/                # TESS Local Map + OpenStreetMap fallback
├── banking/             # UNAVAILABLE sans provider bancaire réel/sandbox
├── hospital/
├── university/
├── ecommerce/
├── telecom/
├── messaging/
├── smart_home/
├── emergency/
└── government/
```

Les providers MOCK de la banque, du commerce, des hôpitaux, de l'université,
de la messagerie et du télécom ne renvoient pas de données sensibles,
personnelles ou d'actions externes fictives avec un statut de succès. Sans
provider configuré, les outils concernés renvoient `UNAVAILABLE` et
`NOT_EXECUTED`.

## Services Core associés

| Composant | Fichier | Rôle |
|-----------|---------|------|
| TESS Connect | `core/integrations/connect.py` | Services connectés par user |
| TESS Skills | `core/skills/registry.py` | Plugins développeur |
| Knowledge Graph | `core/knowledge/local_graph.py` | Connaissance locale Goma |

Voir `registry.json` pour la liste des connectors planifiés.
