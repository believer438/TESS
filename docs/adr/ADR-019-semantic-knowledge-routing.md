# ADR-019 — Routage sémantique des connaissances

- **Statut** : accepté
- **Date** : 2026-10-09
- **Domaine** : orchestrateur, intelligence et RAG

## Problème

Un index RAG ne sait pas, à lui seul, quand il doit être consulté. Le
déclenchement par une liste de formulations faisait dépendre les questions
d'identité, d'architecture ou de capacité d'expressions connues à l'avance.

## Décision

Le classifieur sémantique produit une sortie structurée avec
`information_need` (`none`, `knowledge`, `memory`, `capability`) et
`information_query`. L'orchestrateur valide ces valeurs, choisit la source
déclarée correspondante et ne lance qu'une recherche bornée. Le registre
runtime reste la source d'autorité pour l'état courant ; le RAG versionné sert
les faits documentaires ; la mémoire conversationnelle reste séparée.

Le plan ne donne aucun accès direct au modèle. Les permissions, le namespace,
la pertinence, la vérification de provenance et l'aveu d'inconnu restent des
contrôles déterministes. Un fournisseur indisponible ne devient pas une
classification lexicalement inventée.

## Conséquences

- Une nouvelle formulation ou une nouvelle source peut être comprise sans
  ajouter une règle de mots-clés au Core.
- Les nouveaux agents et outils apparaissent dans le catalogue runtime dès
  leur enregistrement ; leur présence ne prouve pas qu'une action externe est
  disponible.
- Le classifieur consomme un champ de contrat supplémentaire, compatible avec
  les sorties anciennes : l'absence du champ vaut `none`.
- Les recherches initiales restent évitées pour les conversations ordinaires.
