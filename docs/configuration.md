# Configuration TESS

Guide de configuration modulaire pour la plateforme TESS. **Aucun secret réel ne doit être commité** — utilisez uniquement les fichiers `.env.*.example` comme modèles.

## Démarrage rapide

```bash
cd T.E.S.S

# Exemple : configurer uniquement la base pour commencer
cp .env.database.example .env.database
# Ouvrir .env.database et remplacer DATABASE_URL par l'URL copiée depuis Supabase
```

Les fichiers `.env.*.example` sont des modèles indépendants, pas une liste de
fichiers à créer systématiquement. Pour connecter PostgreSQL, le seul fichier
local nécessaire est `.env.database`. Il est ignoré par Git. Les autres modules
peuvent être ajoutés quand leurs fonctions sont configurées. Les clés Supabase
`SUPABASE_URL`, `SUPABASE_ANON_KEY` et `SUPABASE_SERVICE_ROLE_KEY` ne servent
pas à la connexion SQLAlchemy de TESS; `DATABASE_URL` suffit.

Chargement Python centralisé :

```python
from core.config import get_settings

settings = get_settings()
print(settings.summary())  # diagnostic sans secrets
```

## Architecture modulaire

| Fichier | Exemple | Module Python | Description |
|---------|---------|---------------|-------------|
| `.env` | `.env.example` | `PlatformSettings`, `ApiSettings` | Plateforme, API Gateway, CORS |
| `.env.identity` | `.env.identity.example` | `IdentitySettings` | JWT, sessions, PostgreSQL Identity |
| `.env.database` | `.env.database.example` | `DatabaseSettings`, `RedisSettings` | PostgreSQL + Redis |
| `.env.ai` | `.env.ai.example` | `AISettings`, `VoiceSettings` | LLM, embeddings, STT/TTS |
| `.env.connectors` | `.env.connectors.example` | `ConnectorSettings` | Maps, banking, hospital, etc. |
| `.env.security` | `.env.security.example` | `SecuritySettings` | Chiffrement, webhooks, CSRF |
| `apps/tess-mobile/.env` | `.env.mobile.example` | `MobileSettings` | Client Expo (EXPO_PUBLIC_*) |

Tous les modules sont chargés automatiquement via `core/config/env.py` → `env_module_paths()`.

## Variables — plateforme (`.env`)

| Variable | Défaut | Description |
|----------|--------|-------------|
| `TESS_ENV` | `development` | Environnement (`development`, `staging`, `production`) |
| `TESS_EXTERNAL_MODE` | `PRODUCTION` | Mode global des intégrations : `SANDBOX` ou `PRODUCTION`; les fixtures `MOCK` sont réservées aux tests |
| `TESS_LOG_LEVEL` | `info` | Niveau de log (`debug`, `info`, `warning`, `error`) |
| `TESS_SERVICE` | `tess-platform` | Nom du service (health checks, observabilité) |
| `TESS_APP_NAME` | `TESS Platform API` | Nom affiché de l'API Gateway |
| `TESS_DEBUG` | `false` | Mode debug FastAPI |
| `TESS_AUTH_REQUIRED` | `true` | Exiger authentification sur les routes protégées |
| `TESS_AUTH_DEV_BYPASS` | `false` | Bypass auth de développement (à activer explicitement et uniquement localement) |
| `TESS_AGENT_PLUGIN_MODULES` | `[]` | Modules Python de plugins agents de confiance, au format tableau JSON |
| `TESS_AUTONOMY_MAX_STEPS` | `32` | Nombre maximum de tâches dans un plan de mission |
| `TESS_AUTONOMY_MAX_PARALLEL_STEPS` | `8` | Nombre maximum de délégations exécutées en parallèle |
| `TESS_AUTONOMY_MAX_RUNTIME_SECONDS` | `300` | Durée totale maximale d'un plan de mission |
| `TESS_AUTONOMY_MAX_EXTERNAL_CALLS` | `16` | Nombre maximum d'appels aux tools enregistrés dans un plan |
| `TESS_AUTONOMY_MAX_RETRIES_PER_STEP` | `2` | Reprises maximales d'un échec explicitement temporaire dans `AutonomousRuntime`; les délégations métier ne sont pas rejouées automatiquement |
| `TESS_API_KEYS` | `[]` | Clés API au format `key_id=secret|scope1,scope2` (préférer un secret manager) |
| `TESS_ORCHESTRATOR_URL` | `http://localhost:8001` | URL service orchestrateur |
| `TESS_IDENTITY_URL` | `http://localhost:8002` | URL service identité |
| `TESS_POLICY_URL` | `http://localhost:8003` | URL moteur de politiques |
| `TESS_CORS_ORIGINS` | `[localhost:3000,...]` | Origines CORS autorisées (JSON array) |

Un module configuré dans `TESS_AGENT_PLUGIN_MODULES` peut exposer
`register_tess_tools(tool_registry)` et doit exposer
`create_tess_agents(event_bus=..., tool_registry=...)`. Le bootstrap valide
l'identifiant, le contrat `AgentPlugin`, l'existence de chaque outil déclaré,
l'autorisation explicite de cet agent dans `tool.agent_ids` et la déclaration
par l'agent des permissions requises par ses tools. Une erreur de
chargement ou de contrat arrête le démarrage au lieu d'ignorer silencieusement
le plugin. Ces modules exécutent du code Python de confiance : leur allowlist
est une configuration serveur, jamais une donnée envoyée par un utilisateur.
Sans modules configurés, seuls les agents métier canoniques sont activés; ils
incluent `CallAgent` pour les demandes d'appel confirmées.

### Schémas JSON des tools

Le registre vérifie les schémas à l'enregistrement, puis contrôle les appels et
les résultats avec le même sous-ensemble. Les mots-clés de validation pris en
charge sont `type`, `properties`, `required`, `additionalProperties` (booléen),
`items`, `enum`, `minLength`, `maxLength`, `minimum` et `maximum`. Les types
acceptés sont `object`, `array`, `string`, `integer`, `number`, `boolean` et
`null`. Les annotations `$comment`, `$id`, `$schema`, `default`, `description`,
`examples` et `title` sont conservées comme métadonnées, sans effet de validation.

Tout autre mot-clé de schéma, notamment `pattern`, `format`, `$ref`, `oneOf`,
`minItems` ou `maxItems`, est refusé au démarrage : TESS ne doit pas annoncer une
contrainte qu'il ne sait pas appliquer. Les schémas d'entrée et de sortie
utilisés par un plugin doivent rester dans ce sous-ensemble.

Un plugin qui exécute des opérations asynchrones peut également exposer
`register_tess_task_verifiers(task_reconciler)`. Il y enregistre les
vérificateurs des capacités métier. Un adaptateur publie ensuite
`TASK_EXTERNAL_RESULT_AVAILABLE` avec la mission et la tâche concernées.
L'orchestrateur appelle le vérificateur, qui consulte la source métier et
retourne une référence vérifiable. Le signal ne transporte pas le résultat
faisant autorité. Ce hook est facultatif et doit cibler les mêmes identifiants
de capacité que les outils du plugin.

## Variables — identité (`.env.identity`)

Préfixe : `TESS_IDENTITY_`

| Variable | Défaut | Description |
|----------|--------|-------------|
| `TESS_IDENTITY_DATABASE_URL` | URL dev locale | Connexion PostgreSQL async (SQLAlchemy asyncpg) |
| `TESS_IDENTITY_JWT_SECRET_KEY` | placeholder | **Secret JWT** — générer avec `openssl rand -hex 32` |
| `TESS_IDENTITY_JWT_ALGORITHM` | `HS256` | Algorithme de signature JWT |
| `TESS_IDENTITY_ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Durée de vie access token (minutes) |
| `TESS_IDENTITY_REFRESH_TOKEN_EXPIRE_DAYS` | `30` | Durée de vie refresh token (jours) |
| `TESS_IDENTITY_ISSUER` | `tess-identity` | Claim `iss` JWT |
| `TESS_IDENTITY_AUDIENCE` | `tess-platform` | Claim `aud` JWT |
| `TESS_IDENTITY_BCRYPT_ROUNDS` | `12` | Coût bcrypt pour mots de passe |
| `TESS_IDENTITY_OIDC_ISSUER` | vide | Issuer B-ID exact; laisse l'introspection désactivée sans client configuré |
| `TESS_IDENTITY_OIDC_INTROSPECTION_URL` | vide | Endpoint serveur d'introspection des access tokens B-ID |
| `TESS_IDENTITY_OIDC_AUDIENCE` | vide | Audience access token attendue (`b-id` pour B-ID); l'endpoint d'introspection la valide avant de répondre |
| `TESS_IDENTITY_OIDC_CLIENT_ID` | vide | Client confidentiel T.E.S.S. créé et activé dans B-ID |
| `TESS_IDENTITY_OIDC_CLIENT_SECRET` | vide | Secret confidentiel, uniquement dans l'environnement serveur/secret manager |
| `TESS_IDENTITY_OIDC_TIMEOUT_SECONDS` | `5` | Timeout de l'appel d'introspection |

La validation B-ID utilise l'introspection côté serveur. B-ID valide la
signature, l'audience `b-id`, l'issuer et la session active avant de répondre;
sa réponse RFC 7662 ne contient pas de claim `aud`, mais contient `client_id`.
TESS vérifie donc l'issuer, le `client_id` exact configuré, l'activité et
l'expiration. La configuration refuse au démarrage toute audience autre que
`b-id`. Si B-ID inclut `aud` dans sa réponse, TESS le compare à cette valeur.
Seuls les scopes renvoyés par B-ID sont transmis.
L'intégration reste désactivée tant que l'audience et les identifiants du client
confidentiel ne sont pas fournis.
Le login et le renouvellement B-ID doivent rester dans le flux OAuth/OIDC de
l'application cliente; T.E.S.S. n'accepte pas un ID token à la place d'un
access token.

## Variables — base de données (`.env.database`)

| Variable | Défaut | Description |
|----------|--------|-------------|
| `DATABASE_URL` | *(vide)* | URL PostgreSQL Supabase, source de connexion recommandée; copier l'URL exacte du panneau Connect |
| `TESS_DB_SSL_REQUIRE` | `false` | Mettre `true` pour exiger TLS sur la connexion PostgreSQL |
| `TESS_DB_HOST` | `localhost` | Hôte PostgreSQL |
| `TESS_DB_PORT` | `5432` | Port PostgreSQL |
| `TESS_DB_NAME` | `tess_development` | Nom de la base |
| `TESS_DB_USER` | `tess` | Utilisateur PostgreSQL |
| `TESS_DB_PASSWORD` | *(vide)* | Mot de passe PostgreSQL |
| `TESS_DB_ECHO` | `false` | Log SQLAlchemy (debug) |
| `TESS_DB_POOL_SIZE` | `5` | Taille du pool de connexions |
| `TESS_DB_MAX_OVERFLOW` | `10` | Connexions supplémentaires max |
| `TESS_REDIS_HOST` | `localhost` | Hôte Redis |
| `TESS_REDIS_PORT` | `6379` | Port Redis |
| `TESS_REDIS_DB` | `0` | Index Redis |
| `TESS_REDIS_PASSWORD` | *(vide)* | Mot de passe Redis |
| `TESS_REDIS_SSL` | `false` | Connexion TLS Redis |
| `TESS_REDIS_PREFIX` | `tess:` | Préfixe des clés Redis |

Quand `DATABASE_URL` est renseignée, les champs `TESS_DB_HOST`, `TESS_DB_PORT`,
`TESS_DB_NAME`, `TESS_DB_USER` et `TESS_DB_PASSWORD` ne servent pas à établir
la connexion. Pour Supabase, garder `TESS_DB_SSL_REQUIRE=true`. TESS convertit
l'URL PostgreSQL en pilote `asyncpg` pour l'application et en pilote `psycopg`
pour Alembic. Les variables `SUPABASE_*` ne sont pas requises pour cet accès
direct. Si un mot de passe contient `@`, `:`, `/`, `#`, `?` ou un autre
caractère réservé, utiliser sa forme encodée dans l'URL.

## Variables — IA (`.env.ai`)

Préfixe principal : `TESS_` (AI Gateway)

| Variable | Défaut | Description |
|----------|--------|-------------|
| `TESS_AI_PROVIDER` | `openrouter` | Provider unique choisi par déploiement : `openrouter`, `openai`, `groq`, `azure_openai`, `anthropic`, `ollama` ou `heuristic` |
| `TESS_AI_API_KEY` | *(vide)* | Clé API cloud. Alias legacy : `AI_API_KEY` |
| `TESS_AI_BASE_URL` | `https://api.openai.com/v1` | Endpoint compatible OpenAI (`https://api.groq.com/openai/v1` pour Groq) |
| `TESS_AI_MODEL` | `google/gemma-4-31b-it:free` | Modèle chat du provider sélectionné; aucune bascule implicite vers un autre modèle |
| `TESS_AI_EMBEDDING_MODEL` | `text-embedding-3-small` | Modèle embeddings OpenAI |
| `TESS_AI_ANTHROPIC_MODEL` | `claude-3-5-haiku-20241022` | Modèle Anthropic Claude |
| `TESS_AI_AZURE_ENDPOINT` | *(vide)* | Endpoint Azure OpenAI |
| `TESS_AI_AZURE_DEPLOYMENT` | *(vide)* | Déploiement chat Azure |
| `TESS_AI_AZURE_EMBEDDING_DEPLOYMENT` | *(vide)* | Déploiement embeddings Azure |
| `TESS_AI_AZURE_API_VERSION` | `2024-02-15-preview` | Version API Azure |
| `TESS_AI_TIMEOUT_SECONDS` | `8` | Timeout HTTP providers; keep the normal chat path responsive |
| `TESS_AI_MAX_TOKENS` | `384` | Tokens max par complétion; les tâches longues demandent leur budget explicitement |
| `TESS_AI_REQUEST_MAX_CALLS` | `4` | Nombre maximal d’opérations cognitives par requête |
| `TESS_AI_REQUEST_MAX_PROMPT_TOKENS` | `12000` | Plafond cumulé des jetons estimés en entrée |
| `TESS_AI_REQUEST_MAX_COMPLETION_TOKENS` | `1024` | Plafond cumulé des jetons de sortie |
| `TESS_AI_MAX_CONTEXT_TOKENS` | `4096` | Enveloppe estimée entrée et sortie par appel |
| `TESS_AI_PROMPT_CHAR_BUDGET` | `16000` | Limite complémentaire en caractères chez les fournisseurs compatibles |
| `TESS_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Endpoint natif local Ollama |
| `TESS_OLLAMA_MODEL` | *(vide)* | Nom exact du modèle local déjà installé dans Ollama |
| `TESS_AI_TEMPERATURE` | `0.2` | Température LLM |
| `TESS_VECTOR_BACKEND` | `memory` | Backend vectoriel : `memory`, `pgvector` |
| `TESS_VECTOR_DIMENSION` | `1536` | Dimension des embeddings |
| `TESS_VECTOR_PG_TABLE` | `tess_embeddings` | Table pgvector |
| `TESS_STT_PROVIDER` | `heuristic` | Speech-to-Text : `heuristic`, `openai`, `azure_openai` |
| `TESS_STT_MODEL` | `whisper-1` | Modèle STT OpenAI |
| `TESS_TTS_PROVIDER` | `heuristic` | Text-to-Speech : `heuristic`, `openai`, `azure_openai` |
| `TESS_TTS_MODEL` | `tts-1` | Modèle TTS OpenAI |
| `TESS_TTS_VOICE` | `alloy` | Voix TTS par défaut |
| `TESS_TTS_LANGUAGE_DEFAULT` | `fr-CD` | Langue TTS par défaut |

Sans identifiants valides, le fournisseur sélectionné reste indisponible et le
runtime signale cette indisponibilité sans appel réseau ni réponse du provider
heuristique. Celui-ci n'est utilisé que lorsqu'il est explicitement sélectionné
(`TESS_AI_PROVIDER=heuristic`). Un modèle Ollama sans nom de modèle configuré
est lui aussi considéré indisponible.

## Variables — connecteurs (`.env.connectors`)

Préfixe : `TESS_CONNECTOR_`

| Variable | Description |
|----------|-------------|
| `TESS_CONNECTOR_BANKING_SANDBOX_URL` | URL API bancaire sandbox |
| `TESS_CONNECTOR_BANKING_CLIENT_ID` | Client ID OAuth banking |
| `TESS_CONNECTOR_BANKING_CLIENT_SECRET` | Client secret banking |
| `TESS_CONNECTOR_MAPS_PROVIDER` | `tess_local_map`, `openstreetmap`, `google` |
| `TESS_CONNECTOR_MAPS_API_KEY` | Clé API maps (Google, etc.) |
| `TESS_CONNECTOR_NOMINATIM_USER_AGENT` | User-Agent obligatoire pour Nominatim/OSM |
| `TESS_CONNECTOR_HOSPITAL_API_URL` | URL API établissements de santé |
| `TESS_CONNECTOR_HOSPITAL_API_KEY` | Clé API hospital |
| `TESS_CONNECTOR_UNIVERSITY_API_URL` | URL API université |
| `TESS_CONNECTOR_UNIVERSITY_API_KEY` | Clé API université |
| `TESS_CONNECTOR_ECOMMERCE_API_URL` | URL API e-commerce |
| `TESS_CONNECTOR_ECOMMERCE_API_KEY` | Clé API e-commerce |
| `TESS_CONNECTOR_TELECOM_API_URL` | URL API télécom (appels, SMS, notifications) |
| `TESS_CONNECTOR_TELECOM_API_KEY` | Clé API télécom |
| `TESS_CONNECTOR_MESSAGING_API_URL` | URL API messagerie |
| `TESS_CONNECTOR_MESSAGING_API_KEY` | Clé API messagerie |
| `TESS_CONNECTOR_EMERGENCY_DISPATCH_URL` | URL dispatch urgences |
| `TESS_CONNECTOR_GOVERNMENT_API_URL` | URL API administration |
| `TESS_CONNECTOR_GOVERNMENT_API_KEY` | Clé API gouvernement |
| `TESS_CONNECTOR_SMART_HOME_HUB_URL` | URL hub domotique |
| `TESS_CONNECTOR_SMART_HOME_API_KEY` | Clé API IoT |

En Phase 0, laisser ces variables vides : `TESS_EXTERNAL_MODE=MOCK` force les réponses fixtures locales.

### Contrat webhook télécom TESS

Quand `TESS_CONNECTOR_TELECOM_API_URL` est défini, `make_call`, `send_sms` et
`push_notification` passent par ce webhook après les contrôles du registre
d'outils et, pour les appels/SMS, la confirmation déjà consommée une seule fois.
En production, l'URL doit utiliser HTTPS. La clé `TESS_CONNECTOR_TELECOM_API_KEY`
est envoyée uniquement dans l'en-tête `Authorization: Bearer`.

TESS envoie un POST JSON avec `type: TESS_TELECOM_ACTION`, `tool_id`,
`idempotency_key` et `request`. Le webhook doit répondre en HTTP 2xx avec
`accepted: true` et une référence propre à l'action : `call_id` pour un appel,
`message_id` pour un SMS ou `delivery_id` pour une notification. Sans cette
preuve, le résultat reste `OUTCOME_UNKNOWN`; TESS ne dit pas qu'un destinataire
a reçu le message ou qu'un appel s'est terminé. Le fournisseur doit traiter
`Idempotency-Key` de façon idempotente.

Pour les confirmations ultérieures, le fournisseur peut envoyer un POST signé
sur `/api/v1/webhooks/telecom/<provider>` avec `type: TESS_TELECOM_STATUS`, le
`case_id` et le `provider_reference` reçus au dispatch, puis un statut parmi
`SENT`, `DELIVERED`, `ACKNOWLEDGED`, `RINGING`, `ANSWERED`, `COMPLETED`, `FAILED`
ou `REJECTED`. La signature utilise les en-têtes `X-TESS-Webhook-Id`,
`X-TESS-Webhook-Timestamp` et `X-TESS-Webhook-Signature`, avec
`TESS_SECURITY_WEBHOOK_SIGNING_SECRET`. Les callbacks sont anti-rejeu, liés à
une communication déjà présente dans le dossier et ne peuvent pas faire
reculer son statut. Le déclarant reçoit une notification in-app pour les
changements de statut signés, sans coordonnées ni référence fournisseur.

## Variables — sécurité (`.env.security`)

Préfixe : `TESS_SECURITY_`

| Variable | Description |
|----------|-------------|
| `TESS_SECURITY_ENCRYPTION_KEY` | Clé Fernet pour chiffrement au repos |
| `TESS_SECURITY_WEBHOOK_SIGNING_SECRET` | Secret HMAC pour webhooks connecteurs |
| `TESS_SECURITY_CSRF_SECRET` | Secret CSRF apps web |
| `TESS_SECURITY_CORS_ALLOW_CREDENTIALS` | Autoriser cookies cross-origin |

Les secrets JWT restent dans `.env.identity` (`TESS_IDENTITY_JWT_SECRET_KEY`).

## Variables — mobile Expo (`.env.mobile.example`)

Préfixe : `EXPO_PUBLIC_` — **exposé côté client, jamais de secrets**

| Variable | Défaut | Description |
|----------|--------|-------------|
| `EXPO_PUBLIC_API_URL` | `http://localhost:8000/api/v1` | URL API Gateway TESS |
| `EXPO_PUBLIC_USE_MOCKS` | `true` | Mocks locaux vs backend réel |
| `EXPO_PUBLIC_WS_URL` | *(optionnel)* | WebSocket chat temps réel |

Copier vers `apps/tess-mobile/.env`.

## Règles de sécurité

1. **Ne jamais committer** `.env`, `.env.identity`, etc. — seuls les `*.example` sont versionnés.
2. **Phase 0** : `TESS_EXTERNAL_MODE=MOCK` obligatoire (validé par `tools/lint-architecture.mjs`).
3. **Production** : utiliser un Secret Manager (Azure Key Vault, AWS Secrets Manager, KMS).
4. **Agents LLM** : ne jamais exposer PIN, tokens ou clés API aux modèles (spec §62, §127).
5. **Banking** : secrets délégués au provider — TESS ne reçoit jamais le PIN en clair.

## Génération de secrets

```bash
# JWT secret (32 bytes hex)
openssl rand -hex 32

# Clé Fernet (chiffrement au repos)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# Secret webhook générique
openssl rand -base64 48
```

## Références code

- `core/config/settings.py` — façade `TessSettings` / `get_settings()`
- `core/config/env.py` — chemins modules `.env`
- `core/api/config.py` — API Gateway
- `core/identity/config.py` — Identity / JWT
- `core/database/config.py` — PostgreSQL / Redis
- `core/intelligence/config.py` — AI Gateway
- `apps/tess-mobile/src/config.ts` — client Expo
