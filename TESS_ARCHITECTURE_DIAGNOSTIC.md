# Diagnostic architectural T.E.S.S.

Date de l'audit : 2026-10-06  
Portée : pipeline d'entrée chat, cognition, contexte, capacités, dossiers,
LLM Gateway, limites et sécurité.  
Secrets : aucune valeur de `.env`, clé, token ou mot de passe n'est incluse.

## Conclusion

Le socle actuel contient de bonnes frontières de sécurité : le LLM ne doit pas
exécuter directement un outil, les résultats doivent être vérifiés, les dossiers
sont persistants et le contexte est maintenant davantage borné.

Cependant, T.E.S.S. n'est pas encore complètement aligné avec le modèle
« LLM cognitif + orchestrateur contrôleur ». Les écarts principaux sont :

1. une conversation ordinaire cloud passe encore par classification puis
   dialogue : la réponse conversationnelle du classifieur n'est pas injectée
   dans le contexte de dialogue par le flux principal ;
2. avec OpenRouter, un message non trivial peut provoquer classification puis
   dialogue, et parfois réparation ou second passage ;
3. le fallback est maintenant réservé par le `LLMGateway`, mais le budget
   partagé doit encore couvrir toute la chaîne d'une requête ;
4. le prompt déclare quatre types de demandes internes, mais seul
   `capability_request` est actuellement résolu par l'orchestrateur ;
5. les situations sensibles dépendent encore d'une détection heuristique et de
   plusieurs appels LLM avant la réponse ;
6. le rate limiting protège l'API par instance, pas la consommation LLM
   distribuée par utilisateur/session/provider ;
7. les réponses SSE peuvent commencer en `200 OK` avant que le provider LLM
   ait réellement réussi.

Le projet est donc fonctionnellement solide sur les garde-fous, mais encore
trop coûteux et trop séquentiel pour être considéré comme un pipeline cognitif
minimal et dynamique.

## Corrections et vérifications effectuées pendant cet audit

Une correction est effectivement présente dans l'état courant :

1. `core/intelligence/providers/llm_gateway.py` réserve désormais le budget
   pour le fallback en mode complet et en streaming. Le snapshot de budget ne
   peut plus sous-compter un second appel provider.

Le test du contrat de réponse pré-calculée existe dans
`core/tests/test_dialogue_contract.py`, mais l'appelant principal ne l'utilise
pas encore : dans `core/api/services/orchestrator.py`, le contexte envoyé au
dialogue contient toujours `"_precomputed_answer": None`. Ce test vérifie donc
le composant isolé, pas l'intégration complète du flux chat. Le rapport est
intentionnellement corrigé ici pour ne pas présenter cette optimisation comme
déjà active en production.

Tests ajoutés :

- le composant dialogue sait réutiliser une réponse pré-calculée lorsqu'elle
  lui est réellement fournie ;
- un fallback compte comme un second appel dans le budget.

Vérification :

```text
python -m pytest core/tests/test_dialogue_contract.py core/tests/test_intelligence.py -q
```

Les tests ciblés ont précédemment retourné `48 passed`; cette preuve couvre les
unités ciblées, pas l'intégration complète du flux HTTP ni toute la suite.

Ces corrections ne ferment pas encore les demandes `knowledge_request`,
`memory_request` et `context_request`, ni le quota global par session/provider.

## État vérifié du dépôt

La relecture a été effectuée sur le code actuel de la branche de travail. Les
derniers commits observés concernent notamment :

- résolution de demandes abstraites de capacité ;
- réduction de passages LLM dupliqués ;
- auto-connaissance runtime ;
- contexte à la demande ;
- routage des réponses de dialogue par le LLM.

Le présent contrôle Git montre uniquement le rapport non suivi. Les
modifications de code observées lors d'une étape précédente ont depuis
disparu du working tree courant ; elles ne sont donc pas comptées comme preuve
de l'état actuel. Le statut Git observé au moment de cette mise à jour est :

```text
?? TESS_ARCHITECTURE_DIAGNOSTIC.md
```

Le rapport n'autorise ni commit, ni push, ni déploiement.

## Flux actuel d'entrée

Dans `core/api/routes/chat.py`, le flux est actuellement :

```text
requête HTTP
  -> sanitation du texte
  -> détection d'injection
  -> profil d'entrée
  -> récupération de l'historique, sauf fast_path
  -> budget LLM par requête
  -> Orchestrator.process_message
  -> persistance de la conversation
  -> métriques
  -> flux SSE
```

Le `fast_path` évite surtout la lecture de l'historique. Il ne garantit pas
zéro appel LLM : le dialogue local peut encore être appelé pour formuler la
réponse.

### Nombre d'appels typique

Provider local Ollama :

```text
message ordinaire non trivial -> dialogue local -> environ 1 appel
message sensible -> classification locale + dialogue local -> 2 appels
réponse sensible invalide -> réparation locale possible -> jusqu'à 3 appels
```

Provider cloud OpenRouter :

```text
message ordinaire -> classification cloud + dialogue cloud -> au moins 2 appels
réponse structurée invalide -> réparation -> appel supplémentaire possible
demande de capacité abstraite -> résolution puis second dialogue possible
demande d'écosystème -> second passage cognitif possible
fallback provider -> tentative supplémentaire
```

Les appels multiples sont parfois justifiés, mais ils ne sont pas encore
réservés aux seules étapes strictement nécessaires.

## Écart : le classifieur reste une étape cognitive obligatoire

Fichier : `core/intelligence/agents/intent_classifier.py`

Le classifieur produit notamment :

- `intent_type` ;
- `domain` ;
- `risk_level` ;
- `required_agents` ;
- `suggested_workflow` ;
- `conversation_answer` ;
- `clarification_answer`.

Le code contient bien une voie locale qui évite la classification LLM pour une
conversation ordinaire. Cette optimisation ne s'applique pas de la même façon
au provider cloud : un message ordinaire peut encore être envoyé au classifieur
OpenRouter, puis au dialogue.

Le classifieur reste donc plus qu'un simple pré-routeur, alors que l'objectif
demande que la compréhension sémantique appartienne principalement au LLM
principal et que Python conserve les règles de sécurité et de validation.

### Risque

- coût d'entrée doublé sur OpenRouter ;
- latence séquentielle ;
- deux contrats JSON à maintenir ;
- risque de divergence entre l'intention du classifieur et la décision du
  dialogue.

## Écart : réponse du classifieur non réutilisée

Dans `core/api/services/orchestrator.py`, le contexte transmis au dialogue
contient actuellement :

```python
"_precomputed_answer": None
```

Le `DialogueLLMAgent` possède une logique permettant de réutiliser une réponse
déjà produite, mais l'orchestrateur la désactive explicitement. Cela force un
nouvel appel de formulation, même lorsqu'une réponse conversationnelle courte
est déjà disponible.

### Recommandation

Relier le résultat `conversation_answer`/`clarification_answer` au champ
`_precomputed_answer` uniquement pour les tours conversationnels sans action,
sans mémoire, sans connaissance, sans demande de capacité et sans état de
sécurité. Garder le second passage pour les cas où l'orchestrateur a réellement
injecté de nouveaux résultats vérifiés. Le test unitaire existe déjà, mais il
faut encore une preuve d'intégration sur `Orchestrator.process_message`.

## Écart critique : demandes internes déclarées mais non toutes traitées

Le prompt de `core/intelligence/agents/dialogue.py` déclare :

```json
{
  "capability_request": null,
  "knowledge_request": null,
  "memory_request": null,
  "context_request": null
}
```

Le modèle est explicitement autorisé à demander au système une connaissance,
une mémoire ou un contexte supplémentaire.

Dans `core/api/services/orchestrator.py`, la recherche confirme un traitement
spécifique de :

```text
capability_request
```

avec `resolve_capability_request(...)`.

En revanche, aucun traitement équivalent n'est actuellement visible pour :

```text
knowledge_request
memory_request
context_request
```

### Conséquence

Le contrat LLM promet une conversation interne avec l'orchestrateur, mais trois
types de demande peuvent rester sans effet. Le modèle peut identifier ce qui
lui manque sans que le système ne satisfasse réellement cette demande.

### Priorité

P0 architectural. Il faut soit implémenter ces trois résolutions, soit retirer
ces champs du contrat jusqu'à ce que leur comportement soit réellement pris en
charge. Les laisser dans le prompt sans consommateur crée une capacité fictive.

## Écart : capacité et dossier ne suivent pas encore partout le même contrat

L'objectif prévoit :

```text
capability_request
  -> registry
  -> agent/service
  -> tool/connecteur/workflow
  -> vérification
  -> résultat runtime
```

Pour les demandes de clarification sensible, le code de
`core/orchestrator/orchestrator.py` construit directement un dossier dans le
rapport `NEEDS_INFORMATION`.

Cette création peut être fonctionnellement correcte, mais elle ne passe pas
par une demande abstraite du type :

```text
incident_case_management
```

Le système crée ensuite le dossier dans `core/api/services/orchestrator.py` via
`CaseService`, ce qui est réel et persistant. Toutefois, le contrat capacité →
résolution → résultat vérifié n'est pas appliqué de façon uniforme.

### État positif

Le code distingue correctement :

- `DRAFT` ;
- `NEEDS_INFORMATION` ;
- `AWAITING_CONFIRMATION` ;
- `SUCCEEDED` ;
- `FAILED` ;
- `NOT_SENT`.

Un brouillon n'est donc pas automatiquement présenté comme un envoi réalisé.

## Écart : détection de danger trop heuristique

Dans `core/intelligence/agents/intent_classifier.py`,
`_is_sensitive_situation()` utilise des listes de chaînes et exige généralement
à la fois :

1. un terme de danger ;
2. un terme de contexte ou de menace.

Dans `core/intelligence/preprocessor.py`, les marqueurs comme `danger`,
`urgence`, `arme` ou `violence` augmentent la priorité, mais ne créent pas à
eux seuls le dossier.

### Conséquence

Un message ambigu ou formulé différemment peut rester dans la voie générale.
Le LLM n'est pas toujours sollicité avec un état `safety_intake`, alors que le
message peut nécessiter une clarification de sécurité.

### Recommandation

Conserver les règles déterministes pour la sécurité, mais ne pas les utiliser
comme compréhension complète du langage. Une meilleure approche est :

```text
pré-routeur sécurité conservateur
  -> suspicion de risque
  -> état safety_review
  -> clarification courte
  -> classification LLM si nécessaire
```

Il faut préférer une question de sécurité prudente à une réponse ordinaire
lorsque le risque est plausible, sans inventer de pays, de numéro ou d'action.

## Écart : surcharge du contexte

Des améliorations récentes évitent désormais d'envoyer systématiquement le
catalogue complet au dialogue ordinaire. Le dialogue utilise un contexte
compact et ne demande le catalogue que pour certaines questions.

Cela va dans la bonne direction.

Il reste toutefois :

- l'historique avec troncature par longueur plutôt qu'une synthèse factuelle
  complète ;
- la construction du catalogue en amont dans certains chemins même lorsqu'il
  ne sera finalement pas envoyé ;
- plusieurs états runtime regroupés dans le même payload ;
- une troncature finale dans `bound_messages()`, qui limite les caractères mais
  ne remplace pas une sélection sémantique des faits importants.

La limite de caractères est donc une protection de dernier recours, pas encore
une stratégie complète de contexte.

## Écart : budget et fallback

Fichier : `core/intelligence/request_budget.py`

Le budget par requête limite :

- `max_model_calls = 3` ;
- `max_prompt_tokens = 4500` ;
- `max_completion_tokens = 768`.

Fichier : `core/intelligence/providers/llm_gateway.py`

Le primaire réserve le budget et le fallback réserve à son tour un appel
supplémentaire dans `complete()` comme dans `stream()`. Cette correction évite
le sous-comptage local du gateway. Elle ne garantit pas encore, à elle seule,
qu'une suite composée du classifieur, du dialogue, d'une réparation et d'un
fallback partage toujours un plafond global unique.

### État vérifié après relecture

Le code courant réserve bien une seconde fois le budget dans `complete()` et
`stream()` avant le fallback. La correction est donc présente dans le
état courant et couverte par un test unitaire ciblé. Elle ne suffit cependant
pas à limiter une chaîne composée de plusieurs composants indépendants si
ceux-ci créent chacun leur propre budget ; le budget doit rester partagé par
la requête complète.

### Risques

- nombre d'appels réel supérieur au nombre annoncé ;
- tokens réels supérieurs au budget observé ;
- répétition d'un provider après une erreur de crédit ;
- OpenRouter et Groq sollicités dans une même étape sans stratégie de coût
  globale.

### Règle recommandée

```text
402 billing/credits -> circuit fermé, pas de retry immédiat
429 rate limit      -> cooldown contrôlé
5xx/timeout         -> un seul fallback borné
sortie invalide      -> une seule réparation
```

Le fallback doit être réservé dans le même budget que l'appel primaire et
porter une raison explicite.

## Écart : rate limiting non distribué et non LLM-aware

Fichier : `core/api/middleware/rate_limit.py`

La limite actuelle est stockée dans un dictionnaire mémoire par instance et
utilise l'IP cliente.

Elle ne protège pas correctement :

- plusieurs workers ;
- plusieurs instances ;
- utilisateurs partageant une IP ;
- une session qui change d'IP ;
- les tokens LLM par utilisateur ;
- la concurrence Ollama.

Redis est mentionné comme extension mais n'est pas encore le registre de quota
LLM.

## Écart : timeout et concurrence Ollama

Le provider Ollama utilise un timeout configurable d'environ 8 secondes et un
modèle local léger. Les logs EC2 précédemment inspectés ont montré des
traitements autour de 9 à 10 secondes.

Le flux actuel peut donc être :

```text
FastAPI envoie 200 SSE
  -> Ollama dépasse le timeout
  -> le flux reçoit une erreur ou s'arrête
  -> le frontend affiche une erreur générique
```

Le `200` initial ne prouve pas que la génération a réussi.

### Recommandation

- health gate avant de sélectionner Ollama ;
- limite de concurrence explicite ;
- timeout distinct pour classification et génération ;
- fallback limité ;
- événement SSE `error` et état final dégradé explicites ;
- métriques par étape.

## Écart : SSE et état utilisateur

Dans `core/api/routes/chat.py`, le flux SSE commence par un événement de
traitement avant que `_process_message()` ait terminé.

C'est correct pour maintenir la connexion, mais le transport HTTP peut déjà
être `200` lorsque le provider échoue ensuite.

Le frontend doit donc distinguer :

```text
transport commencé
réponse terminée
clarification nécessaire
attente de confirmation
capacité indisponible
provider indisponible
échec réel
```

Une erreur backend ne doit pas être transformée en réponse normale par le
frontend.

## Architecture recommandée

Le meilleur flux économique est dynamique :

```text
1. sanitation et sécurité d'entrée
2. pré-routeur déterministe très court
3. conversation ordinaire -> un seul dialogue léger
4. risque sensible -> safety_review et questions ciblées
5. question de connaissance -> knowledge_request réellement résolu
6. mémoire nécessaire -> memory_request réellement résolu
7. capacité nécessaire -> capability_request résolu par registry
8. exécution validée si autorisée
9. vérification runtime
10. une seule formulation finale avec les résultats vérifiés
```

Le LLM ne reçoit pas le catalogue complet. Il reçoit uniquement :

- le message courant ;
- le minimum d'historique pertinent ;
- les faits récupérés ;
- l'état vérifié ;
- les capacités pertinentes pour l'étape.

## Priorités proposées

### P0 — cohérence du contrat cognitif

- implémenter `knowledge_request` ;
- implémenter `memory_request` ;
- implémenter `context_request` ;
- ou retirer temporairement ces champs du prompt ;
- journaliser la demande interne et son résultat sans exposer le prompt.

La relecture actuelle confirme que seul `capability_request` possède un
consommateur dans `process_message`. Les trois autres champs existent dans
`DialogueDecision`, sont décrits dans le prompt, mais ne déclenchent aucune
résolution équivalente. C'est un écart confirmé, pas une hypothèse.

### P0 — contrôle de coût

- compter les fallbacks dans le budget ;
- ne pas retry une erreur 402 ;
- ajouter un quota par session/utilisateur ;
- limiter les appels internes à une raison explicite.

### P1 — entrée et sécurité

- voie safety_review déterministe avant génération ;
- questions de sécurité locales pour le premier tour ;
- conserver la décision finale et l'état du dossier côté backend.

### P1 — latence

- réutiliser les réponses conversationnelles déjà valides ;
- limiter la concurrence Ollama ;
- séparer les timeouts ;
- ne déclencher le second passage que si de nouvelles données vérifiées ont été
  injectées.

### P1 — observabilité

Mesurer par requête :

- `request_id` ;
- `conversation_id` ;
- provider et modèle ;
- latence par étape ;
- appels LLM réels, y compris fallbacks ;
- tokens estimés et réels ;
- demandes de capacité/connaissance/mémoire ;
- tools exécutés ;
- statut final ;
- retries et erreurs.

Ne jamais enregistrer les clés, prompts complets ou données sensibles par
défaut.

## Tests manquants à renforcer

Les tests devraient prouver explicitement :

- conversation ordinaire avec un seul appel maximum ;
- conversation ordinaire sans catalogue ;
- situation sensible sans action inventée ;
- création réelle et vérifiable du dossier ;
- reprise du même dossier au tour suivant ;
- `knowledge_request` résolu ou refusé explicitement ;
- `memory_request` résolu ou refusé explicitement ;
- `context_request` résolu ou refusé explicitement ;
- capacité absente retournant `CAPABILITY_UNAVAILABLE` ;
- confirmation obligatoire ;
- résultat réellement exécuté distinct d'une intention ;
- fallback compté dans le budget ;
- HTTP 402 sans retry inutile ;
- timeout Ollama ;
- flux SSE terminant en erreur explicite ;
- absence de fuite de diagnostics internes dans la réponse utilisateur.

## Verdict

Le code actuel n'est pas à refaire entièrement. Les frontières principales sont
présentes et plusieurs optimisations récentes sont correctes.

Il reste toutefois une incohérence centrale entre le contrat voulu et le code :
le LLM peut demander plusieurs types d'informations au système, mais
l'orchestrateur ne sait actuellement résoudre explicitement qu'une partie de
ces demandes. Tant que ce contrat n'est pas fermé, T.E.S.S. peut sembler
intelligente dans sa formulation tout en ne récupérant pas réellement ce qui
lui manque.

La priorité n'est donc pas d'ajouter un prompt plus long. Il faut fermer la
boucle :

```text
LLM demande abstraite
  -> orchestrateur résout
  -> résultat vérifié
  -> contexte minimal
  -> LLM répond
```

## Revalidation runtime EC2 — 2026-10-08

Une vérification réelle a été effectuée sur `~/TESS` sans afficher de secret.
La configuration runtime a été orientée vers la chaîne souhaitée :

```text
provider principal : Groq
fallback API       : OpenRouter
provider local     : Ollama désactivé
```

Résultats observés après redémarrage de `tess-api` :

```text
tess-api.service : active
ollama.service   : inactive / disabled
readiness        : READY
database         : UP
identity         : UP
llm              : UP
rag              : UP — PgVectorStore
provider observé : groq
```

Un test minimal `POST /api/v1/chat` avec le message `Bonjour` a retourné une
réponse normale. Le runtime a observé Groq avec un temps de réponse inférieur à
une seconde. OpenRouter a précédemment répondu HTTP 429 lors d'une tentative,
et le fallback Groq a alors permis de conserver le service disponible.

La commande Ollama ne signalait aucun modèle installé au moment du contrôle.
Il n'y avait donc pas de fichier de modèle actif à supprimer ; seul le daemon
Ollama a été arrêté et désactivé. Le code source conserve encore des adaptateurs
Ollama pour compatibilité de développement et tests, mais ils ne sont plus
sélectionnés par la configuration de production EC2.

Cette opération n'a modifié aucun fichier suivi par Git, n'a exposé aucune
clé et n'a effectué ni commit ni push.

## Correction architecturale appliquée — classification sémantique

Le fichier `core/intelligence/agents/intent_classifier.py` a été ajusté pour
que les heuristiques de langage (`capability_question`, demandes
d'information, suivis conversationnels et formulations d'action) ne puissent
plus court-circuiter un provider LLM réel. Avec Groq ou OpenRouter :

```text
message nouveau ou imprévu
  -> LLM de classification
  -> validation du contrat structuré
  -> orchestrateur et policy
```

Le moteur à mots-clés reste disponible uniquement comme dégradation explicite
pour les providers heuristiques. Les contrôles de sécurité et de cohérence du
contrat restent déterministes : une décision qui porte une étiquette
opérationnelle sans déclarer explicitement `action_requested=true` ne peut pas
entrer dans une voie d'exécution.

Un test a été ajouté dans
`core/tests/test_intelligence.py` avec la formulation imprévue « Et maintenant
? ». Il vérifie qu'un provider réel reçoit le message au lieu d'utiliser un
`fast_path` ou une liste de phrases.

Vérification effectuée :

```text
python -m pytest core/tests/test_intelligence.py::TestIntentClassifierLLM core/tests/test_dialogue_contract.py -q
40 passed
```

Cette correction ne supprime pas encore tous les détecteurs historiques du
dépôt. Les règles de sécurité, de permission et de validation doivent être
conservées ; les autres routeurs textuels restants doivent être traités par
domaines, après vérification de leurs consommateurs, pour éviter de casser les
actions réelles ou les connecteurs.

## Deuxième correction — baseline neutre devant un LLM réel

La même classe ne transmet plus le résultat sémantique de `IntentEngine` au
classifieur lorsqu'un provider réel est disponible. Elle transmet désormais un
enveloppe neutre :

```text
provider réel  -> baseline neutre -> interprétation LLM -> validation policy
provider heuristique explicite -> IntentEngine de dégradation
```

Cela évite qu'un mot connu comme `sac`, `police` ou `trafic` décide le domaine
avant que le modèle ait lu l'historique et l'état runtime. Un état incohérent
(`general_query` avec `action_requested=true`) devient une clarification
contrôlée, sans tenter de deviner l'intention par mots-clés.

La vérification ciblée reste à `40 passed`.

## Troisième correction — aucune décision conversationnelle avant le cerveau

`TessOrchestrator._classify_intent` ne court-circuite désormais le
classifieur LLM que lorsque le runtime fonctionne réellement sans façade de
classification (`_intent_classifier is None`). Un `general_query` produit par
le baseline heuristique ne suffit donc plus à déclarer qu'une formulation
nouvelle est ordinaire : avec une façade branchée, elle atteint le modèle,
qui peut l'interpréter selon le dossier, l'historique et l'état disponibles.

Le raccourci reste possible uniquement dans le chemin legacy sans cerveau
connecté ; il ne peut alors déclencher aucune action. La modification a été
vérifiée avec :

```text
python -m pytest core/tests/test_intelligence.py core/tests/test_dialogue_contract.py core/tests/test_orchestrator_execution.py core/tests/test_memory_context_workflows.py -q
82 passed
```

## Quatrième correction — mémoire progressive plutôt que préchargement lexical

La façade API ne précharge plus la mémoire parce qu'une liste de mots a
classé le message comme technique ou contextuel. Pour un tour ordinaire, le
premier passage reste léger ; le dialogue peut demander explicitement une
`memory_request` ou une `knowledge_request`, limitée et scopée à l'utilisateur.
Le résultat vérifié est ensuite injecté dans un seul passage complémentaire.
Les dossiers de sécurité et les contrôles de permission conservent leurs
voies déterministes dédiées.

Vérification : `83 passed` sur les suites intelligence, dialogue,
orchestrateur et mémoire.

## Cinquième correction — réponse de conversation réutilisée

La façade API réutilise maintenant `conversation_answer` lorsque les conditions
suivantes sont toutes vérifiées : la classification vient d'un LLM sans fallback,
le tour est une conversation générale sans action, sans historique, sans dossier,
sans recherche ni résultat métier, et le statut Core est `CONVERSATIONAL`.
Dans les autres cas, `DialogueLLMAgent` reçoit son contexte vérifié et garde son
appel propre. Les tours de recherche, les suivis et les situations avec une
information manquante ne réutilisent donc pas la réponse courte du classifieur.

Les tests vérifient la provenance de la réponse dans `Intent`, les conditions de
réutilisation, et que le passage dialogue ne rappelle pas le modèle lorsqu'une
réponse pré-calculée acceptable lui est fournie. Une validation de bout en bout
avec un provider réel reste à faire dans l'environnement disposant d'un modèle.
