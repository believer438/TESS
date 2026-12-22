# Runtime autonome contrôlé TESS

Le texte de conception fourni décrit une autonomie opérationnelle multi-agents. TESS l’implémente comme une boucle contrôlée, observable et réversible ; il ne s’agit pas de donner aux agents une capacité générale d’auto-modification.

## Ce qui est implémenté

- `core/autonomy/secure_bus.py` : bus agent-à-agent local avec identités, ACL de topics, HMAC, anti-rejeu et taille maximale des messages. L’interface est remplaçable par Redis Streams/RabbitMQ avec TLS et ACL natives.
- `core/autonomy/gatekeeper.py` : arrêt indépendant de la boucle agentique, reprise attribuée à un opérateur, approbations humaines et refus fail-closed. Le même gatekeeper est injecté au bootstrap de production et contrôlé avant chaque délégation d'agent.
- `core/autonomy/runtime.py` : exécution de plans DAG avec validation des dépendances avant exécution, fan-out borné, budgets d’étapes/appels externes/temps, gatekeeper vérifié pour chaque agent et reprise après approbation.
- `core/autonomy/models.py` : contrats de mission, étapes, budgets, approbations, niveaux d’autonomie et états du gatekeeper.
- La boucle DAG de production `TessOrchestrator._execute_plan` applique elle aussi `AutonomyBudget` : nombre d'étapes, appels aux tools du registre, parallélisme et durée totale. Les appels aux tools enregistrés sont comptés de façon conservatrice dans `max_external_calls`.

Le gatekeeper gère également `EMERGENCY_LOCKDOWN` (DEFAULT DENY), l'émission et la révocation de tokens éphémères ainsi qu'un circuit-breaker individuel après erreurs répétées.

## Garanties

Un agent ne peut pas publier sur un topic non autorisé, rejouer un message, dépasser le budget d’une mission, exécuter une action critique sans approbation, ni contourner le kill switch. L’arrêt ou le lockdown opérateur bloque les nouvelles délégations du Core et chaque tentative refusée laisse un événement de résultat et une entrée d’audit. Les tâches déjà transmises à un agent ne sont pas annulées par cet arrêt. L’exécution est toujours rattachée à une mission et à un identifiant de corrélation.
Les handlers peuvent signaler un échec transitoire interne avec `RetryableStepError`; le budget borne alors les reprises. Les actions externes ne sont jamais rejouées automatiquement, car un timeout peut laisser leur résultat de livraison incertain.

## Déploiement progressif

Le bus fourni est adapté aux tests et au développement mono-processus. En production, brancher un broker durable derrière la même interface, activer TLS/mTLS, distribuer les secrets par Vault/KMS, exécuter les agents dans des conteneurs sans root et appliquer des NetworkPolicies. Le gatekeeper doit rester dans un service séparé du worker agentique.

## Limites honnêtes

Le runtime ne prétend pas fournir une conscience, une volonté ou une autonomie illimitée. Les appels externes, les paiements, les urgences et les modifications sensibles restent soumis aux policies, aux outils autorisés et à la validation humaine selon leur niveau de risque.
