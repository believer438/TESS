# T.E.S.S. Protocol Specification v0.1

## Objectif

Ce document définit l'enveloppe minimale commune aux requêtes, exécutions
d'outils, événements et webhooks T.E.S.S. Il complète le contrat OpenAPI
`packages/contracts/openapi/tess-v1.yaml` sans remplacer ce dernier.

## Principes

- Toute requête possède un `request_id` et un `correlation_id`.
- Une action durable possède une `idempotency_key` fournie par le client ou
  générée avant l'exécution.
- Les permissions et la policy sont évaluées avant tout effet externe.
- Une réponse non vérifiée ne peut pas faire passer une mission à
  `COMPLETED`.
- Les modes `MOCK` et `SANDBOX` ne doivent jamais être présentés comme une
  exécution de production.

## Trace context

```json
{
  "request_id": "req_01",
  "correlation_id": "corr_01",
  "mission_id": "mis_01",
  "task_id": "task_01",
  "tool_call_id": "call_01"
}
```

Les identifiants sont opaques, non prédictibles et propagés dans les headers
`X-Request-Id`, `X-Correlation-Id` et, pour les opérations durables,
`Idempotency-Key`.

Les clients machine-à-machine peuvent utiliser `X-API-Key`. La clé est
associée à des scopes explicites ; l'absence de scope ne devient jamais une
permission globale par défaut.

## Cycle d'exécution

```text
PENDING → RUNNING → SUCCESS
                   ↘ FAILED | UNKNOWN | WAITING_EXTERNAL
          ↘ WAITING_APPROVAL | CANCELLED
```

Une erreur d'autorisation, de validation ou de confirmation n'est jamais
retryée automatiquement. Les retries sont limités aux erreurs transitoires et
doivent conserver la même clé d'idempotence.

## Erreurs

Les erreurs publiques utilisent `{code, message, request_id}`. Le champ
`message` ne contient jamais de secret, token, mot de passe ou détail interne
d'un fournisseur. Les codes minimaux sont `AUTH_REQUIRED`, `FORBIDDEN`,
`VALIDATION_ERROR`, `POLICY_DENIED`, `CONFIRMATION_REQUIRED`,
`EXTERNAL_UNAVAILABLE`, `IDEMPOTENCY_CONFLICT` et `INTERNAL_ERROR`.

## Webhooks

Un webhook entrant doit vérifier la signature HMAC, la fraîcheur temporelle et
la non-répétition avant de publier un événement versionné. La signature de
Phase 0 est `v1=HMAC-SHA256(secret, timestamp + "." + body)` et les headers
obligatoires sont `X-TESS-Webhook-Id`, `X-TESS-Webhook-Timestamp` et
`X-TESS-Webhook-Signature`. Le traitement est idempotent et répond rapidement
au fournisseur ; le travail lent passe par un worker. Un payload invalide ou
un Event Bus indisponible ne consomme pas l'identifiant de replay.

## Compatibilité

Les changements incompatibles créent une nouvelle version de contrat. Les
champs ajoutés restent optionnels pendant la période de compatibilité. Aucun
client ne doit dépendre d'un texte libre pour interpréter un état critique.
