# ADR-023 — Un provider LLM sélectionné par déploiement

## Statut

Accepté.

## Contexte

T.E.S.S. doit pouvoir fonctionner avec un modèle choisi sans dépendre d'un
routeur multi-modèle ni basculer vers un provider secondaire lorsque le premier
échoue. Un changement de provider doit être une modification explicite de la
configuration du déploiement.

## Décision

- `TESS_AI_PROVIDER` sélectionne le provider cognitif actif et ses paramètres
  sélectionnent son modèle. Le bootstrap crée une seule instance et la partage
  entre le classifieur, le planificateur et le dialogue.
- Une clé configurée pour un autre provider n'active pas ce provider et ne sert
  pas de secours implicite.
- Si le provider sélectionné n'a pas ses identifiants ou échoue, T.E.S.S.
  signale l'indisponibilité. Le provider heuristique ne devient actif que si
  `TESS_AI_PROVIDER=heuristic` est choisi explicitement.
- Le modèle d'embeddings reste un réglage de recherche distinct; il ne remplace
  pas le modèle conversationnel.

## Conséquences

Le changement de provider est observable et reproductible. Une panne peut
réduire les capacités conversationnelles jusqu'au rétablissement du provider;
T.E.S.S. ne prétend pas avoir raisonné ou exécuté une action pendant cette
indisponibilité.

## Vérification

`create_llm_provider` utilise uniquement le provider sélectionné. Les tests
couvrent la présence d'une clé secondaire sans bascule, l'indisponibilité sans
clé et le mode Ollama sans secours cloud. `tools/tess_ready_check.py` contrôle
la configuration sans appeler le provider; le test réseau reste explicite via
`tools/check_llm.py --call`.
