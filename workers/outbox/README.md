# Outbox worker

Le contrat d’exécution est fourni par `core.events.outbox_worker.OutboxWorker`.
Il consomme les événements `PENDING`/`FAILED`, applique un retry borné avec
backoff exponentiel et place les échecs définitifs en `DEAD_LETTER`.

Le worker ne prétend pas fournir une queue distribuée tant qu’un adaptateur
Redis/SQS/RabbitMQ n’est pas configuré. En mode PostgreSQL, le store outbox
persiste les événements et le worker peut être lancé par un superviseur de
processus avec un dispatcher d’intégration explicite.
