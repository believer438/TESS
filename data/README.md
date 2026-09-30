# Data Platform TESS

Ce répertoire regroupe les artefacts liés à la couche de données :

- **Schémas PostgreSQL** : définis dans `core/database/models/` (un schéma par domaine)
- **Migrations** : `migrations/` (Alembic)
- **Seeds** : `data/seeds/` (données de référence, à ajouter progressivement)

## Schémas PostgreSQL

| Schéma | Domaine | Tables |
|--------|---------|--------|
| `identity` | Identité utilisateur | users, profiles, sessions, devices, consents, connected_accounts |
| `core` | Orchestration métier | conversations, messages, missions, tasks, events |
| `security` | Autorisation | roles, permissions, role_permissions, scopes, policies, approvals |
| `organizations` | Multi-tenant | organizations, organization_roles, memberships |
| `audit` | Traçabilité | audit_logs |
| `geo` | Cartographie | places, roads, buildings, landmarks, observations |
| `legal` | Juridique | cases, documents, references |
| `commerce` | E-commerce | merchants, products, orders, order_items |
| `devices` | IoT plateforme | device_registry, device_capabilities, device_telemetry |

## Conventions

- Clés primaires UUID v4
- Horodatage `created_at` / `updated_at` (sauf audit append-only)
- Métadonnées extensibles via colonnes JSONB
- Pas de jointures cross-schema dans les FK (références UUID logiques entre domaines)

## Commandes utiles

```bash
# Depuis T.E.S.S/
alembic -c migrations/alembic.ini upgrade head
alembic -c migrations/alembic.ini revision --autogenerate -m "description"
```
