# Catalogue de connaissances T.E.S.S.

Ce répertoire contient le catalogue versionné des connaissances que T.E.S.S.
peut ingérer dans son index RAG. Les documents lourds ou sensibles ne sont pas
copiés ici : le catalogue référence leur source canonique dans le dépôt.

## Principes

- `catalog.yaml` est la source de vérité de l'organisation des connaissances.
- Chaque entrée possède un identifiant stable, une version, une catégorie, une
  provenance et un chemin de source versionné par Git.
- Les embeddings et les index pgvector restent des données runtime dans
  Supabase ; ils ne sont jamais commités dans Git.
- Les données runtime (`data/runtime/`) restent exclues du dépôt.
- Une ingestion doit être explicite, traçable et exécutée après validation du
  catalogue.
- Les connaissances publiques et les connaissances tenant-scoped doivent être
  distinguées ; aucune donnée privée ne doit être ajoutée au catalogue public.
- Les faits dynamiques (modèle effectif, agents, outils, workflows et état de
  déploiement) sont reconstruits depuis les registres/configurations runtime ;
  ils ne doivent pas être figés dans `records.yaml`.

## Organisation

| Catégorie | Finalité |
|---|---|
| `governance` | règles de sécurité, confidentialité et gouvernance |
| `architecture` | contrats internes, limites de services et routage |
| `api` | contrats d'API et recherche RAG |
| `agents` | manifests et capacités déclarées des agents |
| `workflows` | scénarios YAML versionnés |
| `operations` | exploitation, déploiement et reprise |
| `domain` | connaissances métier ou géographiques validées |

## Validation

Depuis la racine du dépôt :

```bash
python tools/knowledge_catalog.py validate
python tools/knowledge_catalog.py list
alembic -c migrations/alembic.ini upgrade head
python tools/seed_knowledge.py
python tools/knowledge_status.py
```

L'ingestion vers pgvector doit rester une étape séparée et explicite. Le
catalogue ne déclenche jamais automatiquement une écriture en base au démarrage
de l'API.
