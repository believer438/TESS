# Recherche RAG T.E.S.S.

## Contrat

`POST /api/v1/knowledge/search` nécessite une authentification utilisateur.

```json
{
  "query": "texte à retrouver",
  "top_k": 5
}
```

La réponse contient uniquement les chunks du namespace de l'utilisateur,
ainsi que `source_id`, `source_type`, `citation` et les métadonnées de
provenance. Le backend ne mélange pas les espaces mémoire entre utilisateurs.

## Règles

- La recherche lit l'index pgvector configuré par TESS.
- Une indisponibilité de l'index répond `503` ; elle ne fabrique pas de
  connaissance et ne bascule pas silencieusement vers un autre tenant.
- L'ingestion de connaissances reste gouvernée par la revue humaine du module
  Learning. Ce endpoint n'autorise aucune écriture.
