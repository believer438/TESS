# T.E.S.S. Developer Quickstart

Ce guide utilise le mode local/mock. Il ne crée aucune opération bancaire,
paiement, appel ou notification réelle.

## 1. Démarrer l'API

Depuis la racine du dépôt :

```bash
copy .env.example .env
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

En développement, obtenir un token via la frontière Identity puis l'envoyer en
Bearer. Les routes métier restent protégées lorsque
`TESS_AUTH_REQUIRED=true`.

## 2. Chat TypeScript

```ts
import { TessClient } from "@tess-ai/sdk";

const client = new TessClient({
  baseUrl: "http://127.0.0.1:8000/api/v1",
  accessToken: process.env.TESS_ACCESS_TOKEN,
});

const result = await client.chat.create({ message: "Bonjour TESS" });
console.log(result.reply, result.request_id);
```

Pour une intégration serveur, une clé API peut être fournie dans le header
`X-API-Key`. Elle est déclarée côté environnement sous la forme
`key_id=secret|scope1,scope2`; aucune clé ne doit être commitée.

## 3. Déclarer un tool

```ts
await client.tools.register({
  tool_id: "demo.lookup",
  name: "Demo Lookup",
  permissions: ["demo:read"],
  risk_level: "LOW",
  input_schema: { type: "object" },
  output_schema: { type: "object" },
});
```

La déclaration ajoute un contrat au registre local. Elle ne configure aucun
secret et n'appelle aucun fournisseur externe.

## 4. Python

```python
from tess_sdk import TessClient

client = TessClient(
    "http://127.0.0.1:8000/api/v1",
    access_token="TOKEN",
)
reply = client.chat_create("Bonjour TESS")
print(reply["reply"])
```

## 5. OAuth PKCE

Utiliser `POST /connect/{service_id}/oauth/start` avec un `code_challenge`
S256 généré par le client. Le `state` retourné est à conserver et à vérifier
au callback. En Phase 0, l'URL est simulée et le service reste en mode `MOCK`.

## 6. Webhooks

Les fournisseurs doivent signer le corps brut avec :

```text
v1=HMAC-SHA256(secret, timestamp + "." + body)
```

et fournir `X-TESS-Webhook-Id`, `X-TESS-Webhook-Timestamp` et
`X-TESS-Webhook-Signature`. Un webhook accepté est publié dans l'Event Bus et
un replay est reconnu sans être retraité.

## 7. CLI

Après installation locale du SDK Python :

```bash
python -m tess_sdk.cli chat message "Bonjour TESS"
python -m tess_sdk.cli tools list
python -m tess_sdk.cli tools register --tool-id demo.lookup --name "Demo Lookup"
python -m tess_sdk.cli oauth start banking --provider bank-demo \
  --redirect-uri http://localhost:3000/oauth/callback \
  --code-challenge <pkce-challenge>
```

Le token ou la clé API sont lus depuis `TESS_ACCESS_TOKEN` ou `TESS_API_KEY`.
# Rappels et suivi

Le service `core/tasks/reminders.py` fournit le contrat Phase 0 des rappels :

- `POST /api/v1/reminders` crée un rappel `in_app` avec une date ISO-8601
  timezone-aware ;
- `GET /api/v1/reminders` ne retourne que les rappels de l'utilisateur courant ;
- `POST /api/v1/reminders/{id}/complete` ou `/cancel` clôture le suivi ;
- `POST /api/v1/reminders/tick` traite uniquement les rappels de l'utilisateur
  courant ; la patrouille monitoring traite le cycle global.

Une échéance émet `REMINDER_DUE`. En Phase 0, l'événement est observable mais
aucun SMS, appel ou notification externe n'est affirmé comme envoyé.
