# Workers

Les workers consomment des jobs versionnés, utilisent une clé d'idempotence,
ont une politique de retry bornée et envoient les échecs définitifs dans une
DLQ. Aucun worker ne doit bloquer une requête utilisateur longue.

`TESS_WORKER_MODE=OUTBOX` active le runner durable. Il exige
`TESS_OUTBOX_DISPATCH_URL` et `TESS_OUTBOX_DISPATCH_SECRET`; sans ces deux
variables, le runtime reste en `ARCHITECTURE_ONLY` et n'effectue aucun appel
réseau. Les événements envoyés au dispatcher portent une signature HMAC
`X-TESS-Event-Signature`.

Le dispatcher interne réserve atomiquement un événement pendant sa livraison,
refuse les doublons simultanés avec `503` (le worker peut alors retenter), puis
enregistre le replay après succès. Ce garde-fou est en mémoire et ne couvre que
le processus courant avec une fenêtre TTL : un redémarrage ou plusieurs
réplicas peuvent redélivrer un événement. Les effets des abonnés doivent donc
rester idempotents; une inbox durable partagée est nécessaire avant d'activer
plusieurs réplicas avec garantie d'idempotence distribuée.
