# Observabilité

Chaque service expose conceptuellement `/health`, `/ready` et `/metrics`.
Les logs sont structurés et redigés. Les traces utilisent les identifiants
`request_id`, `correlation_id`, `mission_id`, `task_id` et `tool_call_id`.

Le parcours observable est :

`mobile/web → gateway → core → orchestrator → agent → tool → service →
integration → external API`.

Indicateurs minimum :

- latence et taux d'erreur par service ;
- agents `ONLINE/DEGRADED/OFFLINE` ;
- profondeur de queue et taille de DLQ ;
- refus de policy et escalades humaines ;
- synchronisation offline ;
- appels modèle et coût estimé ;
- échecs d'intégrations sans exposer leur secret.
