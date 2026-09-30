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
