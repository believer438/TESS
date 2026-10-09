# Recherche RAG T.E.S.S.

## Contrat

La table canonique `core.knowledge_records` est la source de vérité. La table
`core.tess_embeddings` est uniquement son index sémantique et chaque embedding
de connaissance doit conserver `knowledge_id`, `knowledge_version` et
`knowledge_status`.

`POST /api/v1/knowledge/search` nécessite une authentification utilisateur.

```json
{
  "query": "texte à retrouver",
  "top_k": 5
}
```

La réponse contient les chunks du namespace de l'utilisateur et les
connaissances publiques vérifiées, ainsi que `source_id`, `source_type`,
`citation` et les métadonnées de provenance. Le backend ne mélange jamais les
espaces mémoire privés entre utilisateurs.

Les imports internes passent par `RAGService.ingest_document()`. Cette entrée
découpe le texte en chunks bornés avec chevauchement, conserve
`document_id`, `chunk_index`, `chunk_count`, les offsets, la citation et les
métadonnées de version, puis crée un embedding par chunk dans le namespace du
tenant. Elle ne remplace pas l'enregistrement canonique : les versions et le
statut de vérité restent gouvernés par `KnowledgeRecord`.

## Règles

- La recherche lit l'index pgvector configuré par TESS.
- Une indisponibilité de l'index répond `503` ; elle ne fabrique pas de
  connaissance et ne bascule pas silencieusement vers un autre tenant.
- L'ingestion de connaissances reste gouvernée par la revue humaine du module
  Learning. Ce endpoint n'autorise aucune écriture.
- Les connaissances publiques sont écrites par un import explicite et validé,
  jamais au démarrage de l'API.
- Les connaissances obsolètes, expirées, supprimées ou remplacées ne sont pas
  servies par la recherche active, mais leur historique canonique est conservé.

## Réconciliation et état runtime

Avant de retourner un résultat vectoriel qui porte un `knowledge_id`, TESS
recherche la version active correspondante dans `core.knowledge_records`. Un
embedding dont la version ne correspond plus à la version canonique actuelle
est écarté ; la réponse conserve alors la provenance, la preuve, la priorité,
la vérification et la fenêtre de validité de la ligne canonique.

Les questions portant sur l'état actuel de TESS (provider/modèle, agents,
outils ou workflows) reçoivent en plus des observations générées directement
depuis les registres et la configuration runtime. Ces observations ont une
source `runtime://tess` et ne sont jamais remplacées par un ancien texte RAG.
