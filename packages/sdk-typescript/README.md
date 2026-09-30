# `@tess-ai/sdk`

SDK TypeScript minimal, provider-neutral et sans dépendance externe. Il couvre
les contrats API Phase 0 : chat, découverte/enregistrement de tools et démarrage
OAuth PKCE.

```ts
import { TessClient } from "@tess-ai/sdk";

const tess = new TessClient({
  baseUrl: "https://api.example.test/api/v1",
  accessToken: process.env.TESS_ACCESS_TOKEN,
});

const reply = await tess.chat.create({ message: "Bonjour TESS" });
const tools = await tess.tools.list();
```

Le SDK ne fabrique aucun secret, ne contourne aucune policy et ne présente pas
les modes `MOCK`/`SANDBOX` comme des opérations de production.
