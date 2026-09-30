# TESS IoT Contract v0.1

Les passerelles MQTT/CoAP ne donnent pas d'accès direct aux agents. Elles
doivent remettre une lecture validée au `IoTIngestionService`, qui publie
ensuite les événements sur l'Event Bus et transmet les anomalies au monitoring.

Une lecture comporte au minimum : `reading_id`, `sensor_id`, `kind`, `value`,
`unit`, `observed_at` avec fuseau horaire. Les coordonnées sont validées dans
les bornes géographiques et les lectures répétées sont idempotentes.

Les seuils Phase 0 sont déterministes et transparents (qualité de l'air,
température, bruit, foule). Ils produisent une alerte `WARNING` ou `CRITICAL`;
aucune action externe n'est déclenchée automatiquement.

API :

- `POST /api/v1/iot/readings` — permission `iot:ingest`, réponse `202`;
- `GET /api/v1/iot/snapshot` — permission `iot:read`.
