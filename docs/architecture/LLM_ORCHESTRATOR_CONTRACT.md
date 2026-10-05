# Contrat LLM ↔ orchestrateur

Le LLM est l'interface de compréhension et de dialogue de TESS. Il ne possède
aucun droit d'exécution. Pour chaque message, l'orchestrateur lui transmet un
catalogue runtime JSON contenant les agents disponibles, leurs capacités, les
tools autorisés, leurs schémas d'entrée/sortie, les permissions, le niveau de
risque et l'état des connecteurs de l'utilisateur. Aucun secret n'est inclus.

Le LLM renvoie une décision structurée (`ANSWER`, `CAPABILITY_QUESTION`,
`ACTION_REQUEST`, `INCOMPLETE_REPORT`, `FOLLOW_UP` ou `REFUSAL`). Une question
sur une action ne déclenche pas d'action. Une demande incomplète retourne les
champs manquants et une question. Le champ `execute_now` est toujours neutralisé
par le runtime : seule la politique et l'orchestrateur peuvent autoriser une
exécution.

Le pipeline est :

```text
message → décision LLM JSON → validation orchestrateur → clarification ou
confirmation → agent → tool → connecteur → résultat vérifié → réponse LLM
```

Le LLM ne peut pas annoncer une réussite sans résultat vérifié. Si une capacité
ou un connecteur manque, TESS doit expliquer la limite et ne pas produire de
référence fictive. Les actions sont journalisées dans la mission et le dossier
conversationnel afin que les messages suivants poursuivent le même contexte.
