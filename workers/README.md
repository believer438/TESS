# Workers

Les workers consomment des jobs versionnés, utilisent une clé d'idempotence,
ont une politique de retry bornée et envoient les échecs définitifs dans une
DLQ. Aucun worker ne doit bloquer une requête utilisateur longue.

`TESS_WORKER_MODE=OUTBOX` active le runner durable. Il exige
`TESS_OUTBOX_DISPATCH_URL` et `TESS_OUTBOX_DISPATCH_SECRET`; sans ces deux
variables, le runtime reste en `ARCHITECTURE_ONLY` et n'effectue aucun appel
réseau. Les événements envoyés au dispatcher portent une signature HMAC
`X-TESS-Event-Signature`.
