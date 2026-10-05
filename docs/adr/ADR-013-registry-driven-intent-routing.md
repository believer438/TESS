# ADR-013 — Routage d’intentions piloté par le registre actif

## Statut

Accepté

## Contexte

Le LLM TESS enrichit la classification, mais l’ancien moteur conservait une
seconde liste de domaines et d’agents dans `IntentEngine`. Un agent pouvait
donc être correctement enregistré tout en restant invisible au routage tant
qu’une table Core supplémentaire n’était pas modifiée.

## Décision

Le registre Core actif devient la source de vérité pour les agents associés à
un domaine et pour le routage par mots-clés déclarés dans leurs manifests.
Les tables historiques restent uniquement un fallback de compatibilité lorsque
`IntentEngine` est construit sans registre, notamment dans des tests isolés.
Les workflows sont découverts dans `workflows/*.yaml` au démarrage.

Le LLM reçoit une vue compacte et spécialisée du catalogue. Il ne reçoit pas
les capacités de toute la plateforme et ne peut jamais exécuter directement un
tool.

## Conséquences

- ajouter un agent déclaré au registre suffit pour le rendre routable par son
  domaine et ses mots-clés ;
- les capacités absentes restent refusées ou expliquées ;
- en mode registre réel, l'absence d'agent reste une absence : le superviseur
  de surveillance n'est jamais injecté comme agent métier de remplacement ;
- les tests unitaires sans bootstrap conservent leur comportement historique ;
- les tables historiques devront être retirées après migration complète des
  consommateurs qui les utilisent encore.
