# TESS — runbook Phase 0

## Démarrage local

```bash
cd artifacts/TESS
cp .env.example .env
docker compose -f infrastructure/docker/compose.phase0.yml up --build
```

Ne jamais utiliser ce compose tel quel en production. Les volumes, mots de
passe et réseau sont locaux.

## Vérifications

```bash
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/ready
curl -fsS http://localhost:8001/health
curl -fsS http://localhost:8001/ready
```

Une route de domaine `501 PHASE_0_CONTRACT_ONLY` est un comportement attendu,
pas une confirmation d'échec d'une action métier.

## Arrêt et rollback

```bash
docker compose -f infrastructure/docker/compose.phase0.yml down
```

Les migrations doivent être appliquées dans l'ordre. Pour un rollback de la
migration Phase 0, examiner `database/migrations/0003_phase0_platform.down.sql`
et sauvegarder avant toute opération destructive.

La migration `005_reminders_learning` rend les rappels et retours
d'apprentissage redémarrage-sûrs. Vérifier qu'elle est appliquée avant
d'activer `db_available` en environnement partagé.

La migration `006_monitoring_alerts` rend les alertes de patrouille
redémarrage-sûres. L'API de lecture exige `monitoring:read`; le lancement
d'une patrouille exige en plus `monitoring:control`.

La migration `007_channel_messages` conserve l'idempotence des webhooks
entrants multicanaux après redémarrage lorsque PostgreSQL est disponible.

Les lectures IoT passent par `/api/v1/iot/readings`; vérifier la validation
du capteur et les alertes monitoring avant toute activation d'un connecteur
MQTT/CoAP réel.

La migration `008_iot_readings` restaure les dernières lectures validées après
redémarrage lorsque PostgreSQL est disponible.

## Incidents

- API indisponible : vérifier `/health`, puis logs et dépendances PostgreSQL/Redis.
- AI Gateway indisponible : aucune demande d'inférence ne doit être considérée
  comme réussie.
- Worker arrêté : aucune tâche ne doit être marquée terminée ; inspecter la DLQ
  lors de la phase de queue durable.
- Secret détecté dans un payload : bloquer, purger les logs concernés et créer
  un audit de sécurité sans reproduire la valeur.
