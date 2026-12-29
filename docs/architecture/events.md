# Contrat d'événement

Tout événement doit respecter cette forme :

```json
{
  "event_id": "evt_synthetic",
  "event_type": "MissionCreated",
  "version": 1,
  "timestamp": "2026-01-01T00:00:00.000Z",
  "producer": "core",
  "correlation_id": "corr_synthetic",
  "causation_id": null,
  "payload": {}
}
```

Les payloads ne contiennent que les données nécessaires. Les secrets, PIN,
tokens bruts et credentials sont interdits. Un consommateur doit tolérer les
champs additionnels et refuser explicitement une version inconnue.

## Cycle d'un tool

Le runtime Python publie `TOOL_EXECUTION_STARTED` puis
`TOOL_EXECUTION_FINISHED` autour d'un appel effectué par un agent canonique.
Les deux événements utilisent le `correlation_id` de la requête et identifient
le tool, l'agent, la mission et, si disponible, la tâche. L'événement de fin
contient uniquement `tool_status` et `verified`; en cas d'erreur, `error_code`
contient le nom de la classe d'erreur.

Les arguments et résultats métier ne sont jamais recopiés dans ces événements.
Ces types restent internes au bus et ne font pas partie de la liste autorisée
du flux SSE navigateur; le résultat complet suit le chemin de réponse protégé.
