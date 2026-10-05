# ADR-015 — Système de connaissance canonique et runtime

- **Statut** : accepté
- **Date** : 2026-10-05
- **Domaine** : mémoire, RAG et connaissance interne de T.E.S.S.

## Décision

Les connaissances versionnées de T.E.S.S. sont conservées dans
`core.knowledge_records`, avec provenance, preuve, priorité de source, statut
de vérification, confiance et validité temporelle. `core.tess_embeddings` est
uniquement un index pgvector : chaque embedding doit porter `knowledge_id`,
`knowledge_version` et `knowledge_status`.

Les imports sont explicites et reproductibles via `tools/seed_knowledge.py`.
Le catalogue et les fiches YAML sont versionnés dans Git ; les données
dynamiques ne sont pas figées dans ces fichiers.

## État actuel et conflits

Les questions sur le provider, le modèle, les agents, les outils et les
workflows reçoivent des observations provenant directement de la configuration
et des registres runtime. Ces observations ont priorité sur les chunks
documentaires plus anciens.

Avant une réponse RAG, le système réconcilie la version de l'embedding avec la
ligne canonique active, sa fenêtre de validité et son statut. Les groupes de
conflit sont arbitrés par priorité de source ; une égalité non résolue reste
marquée `disputed` au lieu d'être transformée en vérité.

## Conséquences

- L'historique est conservé et les versions obsolètes ne sont pas servies dans
  la recherche active.
- Une panne de pgvector ne doit pas devenir une fausse réponse ; l'état
  runtime peut être exposé séparément lorsqu'il est disponible.
- L'ingestion de nouvelles connaissances doit passer par une source revue,
  un identifiant stable et une version explicite.
