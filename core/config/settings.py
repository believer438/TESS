"""Configuration centralisée TESS — pydantic-settings chargeant tous les modules .env."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.config.env import env_module_paths
from core.database.config import DatabaseSettings, RedisSettings

_ENV_FILES = env_module_paths()


class PlatformSettings(BaseSettings):
    """Variables plateforme globales — fichier `.env` racine."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_prefix="TESS_",
        extra="ignore",
        populate_by_name=True,
    )

    env: str = "development"
    external_mode: str = "PRODUCTION"
    allow_mock_connectors: bool = False
    agent_plugin_modules: list[str] = Field(default_factory=list)
    autonomy_max_steps: int = Field(default=32, ge=1, le=1000)
    autonomy_max_parallel_steps: int = Field(default=8, ge=1, le=64)
    autonomy_max_runtime_seconds: float = Field(default=300, gt=0, le=86_400)
    autonomy_max_external_calls: int = Field(default=16, ge=0, le=500)
    autonomy_max_retries_per_step: int = Field(default=2, ge=0, le=10)
    log_level: str = "info"
    service: str = "tess-platform"


class ApiSettings(BaseSettings):
    """Configuration API Gateway."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_prefix="TESS_",
        extra="ignore",
    )

    app_name: str = "TESS Platform API"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"
    debug: bool = False

    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3000",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:8081",
        "http://127.0.0.1:8081",
        "http://localhost:19006",
        "http://127.0.0.1:19006",
        "exp://localhost:8081",
        "exp://127.0.0.1:8081",
    ]

    orchestrator_url: str = "http://localhost:8001"
    identity_url: str = "http://localhost:8002"
    policy_url: str = "http://localhost:8003"

    auth_required: bool = True
    auth_dev_bypass: bool = False
    api_keys: list[str] = Field(default_factory=list)

    cors_strict: bool = True
    rate_limit_enabled: bool = True
    rate_limit_max_requests: int = 120
    rate_limit_window_seconds: int = 60


class IdentitySettings(BaseSettings):
    """Configuration Identity — JWT local et validation B-ID OIDC."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_prefix="TESS_IDENTITY_",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://tess:tess_dev_only@localhost:5432/tess_development"
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    issuer: str = "tess-identity"
    audience: str = "tess-platform"
    oidc_issuer: str = ""
    oidc_introspection_url: str = ""
    oidc_audience: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = Field(default="", repr=False)
    oidc_timeout_seconds: float = 5.0
    bcrypt_rounds: int = 12

    def validate_runtime_secrets(self) -> None:
        """Refuse les secrets JWT absents ou manifestement de développement."""
        if self.jwt_secret_key:
            return
        if self.model_config.get("env_prefix") == "TESS_IDENTITY_":
            return
        raise ValueError("TESS_IDENTITY_JWT_SECRET_KEY doit être fourni")


class AIProviderName(StrEnum):
    OPENROUTER = "openrouter"
    OPENAI = "openai"
    GROQ = "groq"
    AZURE_OPENAI = "azure_openai"
    ANTHROPIC = "anthropic"
    OLLAMA = "ollama"
    HEURISTIC = "heuristic"


class VectorBackend(StrEnum):
    MEMORY = "memory"
    PGVECTOR = "pgvector"


class AISettings(BaseSettings):
    """Paramètres du AI Gateway — préfixe TESS_ (ex. TESS_AI_PROVIDER)."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_prefix="TESS_",
        extra="ignore",
        populate_by_name=True,
    )

    def __init__(self, **values):
        # Pydantic Settings treats validation aliases as the canonical input
        # names. Map explicit Python constructor arguments to those aliases so
        # tests and embedded callers are not unexpectedly overridden by .env.
        explicit = {
            field_name: values[field_name]
            for field_name in (
                "ai_provider",
                "ai_api_key",
                "ai_base_url",
                "ai_model",
                "ai_embedding_model",
            )
            if field_name in values
        }
        for field_name in explicit:
            if field_name in values:
                values[field_name.upper()] = values.pop(field_name)
        super().__init__(**values)
        for field_name, value in explicit.items():
            object.__setattr__(self, field_name, value)

    ai_provider: AIProviderName = Field(
        default=AIProviderName.OPENROUTER,
        validation_alias=AliasChoices("TESS_AI_PROVIDER", "AI_PROVIDER", "ai_provider"),
    )
    ai_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TESS_AI_API_KEY", "AI_API_KEY", "ai_api_key"),
    )
    ai_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias=AliasChoices("TESS_AI_BASE_URL", "AI_BASE_URL", "ai_base_url"),
    )
    ai_model: str = Field(
        default="google/gemma-4-31b-it:free",
        validation_alias=AliasChoices("TESS_AI_MODEL", "AI_MODEL", "ai_model"),
    )
    ai_embedding_model: str = Field(
        default="text-embedding-3-small",
        validation_alias=AliasChoices(
            "TESS_AI_EMBEDDING_MODEL", "AI_EMBEDDING_MODEL", "ai_embedding_model"
        ),
    )
    ai_azure_endpoint: str | None = None
    ai_azure_deployment: str | None = None
    ai_azure_embedding_deployment: str | None = None
    ai_azure_api_version: str = "2024-02-15-preview"
    ai_anthropic_model: str = "claude-3-5-haiku-20241022"
    # A chat turn must fail over quickly; waiting 30 seconds for one provider
    # makes even a greeting feel frozen when the provider is unavailable.
    ai_timeout_seconds: float = 8.0
    # Paramètre conservé pour compatibilité avec l'adaptateur local legacy.
    # Le déploiement sélectionne un seul fournisseur et modèle; aucune clé
    # d'un autre fournisseur ne sert de secours implicite.
    ollama_timeout_seconds: float = Field(
        default=20.0,
        validation_alias=AliasChoices(
            "TESS_OLLAMA_TIMEOUT_SECONDS", "OLLAMA_TIMEOUT_SECONDS", "ollama_timeout_seconds"
        ),
    )
    # Les appels courts (classification et dialogue) ne doivent pas réserver
    # inutilement un grand budget chez un provider facturé au token.
    ai_max_tokens: int = 384
    ai_request_max_calls: int = Field(default=4, ge=1, le=32)
    ai_request_max_prompt_tokens: int = Field(default=12000, ge=256)
    ai_request_max_completion_tokens: int = Field(default=1024, ge=1)
    ai_max_context_tokens: int = Field(default=4096, ge=256)
    ai_prompt_char_budget: int = Field(
        # Enveloppe en caractères, complémentaire au plafond de jetons du Core.
        default=16000,
        validation_alias=AliasChoices(
            "TESS_AI_PROMPT_CHAR_BUDGET", "AI_PROMPT_CHAR_BUDGET", "ai_prompt_char_budget"
        ),
    )
    ai_temperature: float = 0.2
    # Le LLM est le cerveau par défaut. Le mode heuristique reste disponible
    # uniquement comme dégradation explicite lorsque les fournisseurs sont
    # réellement indisponibles.
    ai_enrich_intent: bool = True
    ai_enrich_plan: bool = Field(
        default=True,
        validation_alias=AliasChoices("TESS_AI_ENRICH_PLAN", "AI_ENRICH_PLAN", "ai_enrich_plan"),
    )

    # Providers configurés derrière le LLM Gateway. Les clés dédiées évitent
    # de réutiliser par erreur la clé du provider primaire pour le fallback.
    openrouter_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("OPENROUTER_API_KEY", "TESS_OPENROUTER_API_KEY"),
    )
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1",
        validation_alias=AliasChoices("OPENROUTER_BASE_URL", "TESS_OPENROUTER_BASE_URL"),
    )
    openrouter_model: str = Field(
        # Keep the default on a currently free OpenRouter route. Deployments
        # may override it, but TESS must not silently select a paid model.
        default="google/gemma-4-31b-it:free",
        validation_alias=AliasChoices("OPENROUTER_MODEL", "TESS_OPENROUTER_MODEL"),
    )
    openrouter_embedding_model: str = Field(
        default="openai/text-embedding-3-small",
        validation_alias=AliasChoices("OPENROUTER_EMBEDDING_MODEL", "TESS_OPENROUTER_EMBEDDING_MODEL"),
    )
    groq_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GROQ_API_KEY", "TESS_GROQ_API_KEY"),
    )
    groq_base_url: str = Field(
        default="https://api.groq.com/openai/v1",
        validation_alias=AliasChoices("GROQ_BASE_URL", "TESS_GROQ_BASE_URL"),
    )
    groq_model: str = Field(
        default="qwen/qwen3.8-27b",
        validation_alias=AliasChoices("GROQ_MODEL", "TESS_GROQ_MODEL"),
    )
    ollama_base_url: str = Field(
        default="http://127.0.0.1:11434",
        validation_alias=AliasChoices("OLLAMA_BASE_URL", "TESS_OLLAMA_BASE_URL"),
    )
    ollama_model: str = Field(
        default="",
        validation_alias=AliasChoices("OLLAMA_MODEL", "TESS_OLLAMA_MODEL"),
    )
    ollama_context_tokens: int = Field(
        default=2048,
        validation_alias=AliasChoices(
            "TESS_OLLAMA_CONTEXT_TOKENS", "OLLAMA_CONTEXT_TOKENS", "ollama_context_tokens"
        ),
    )

    vector_backend: VectorBackend = VectorBackend.MEMORY
    vector_dimension: int = 1536
    vector_pg_table: str = "tess_embeddings"

    def has_llm_credentials(self) -> bool:
        if self.ai_provider == AIProviderName.HEURISTIC:
            return False
        if self.ai_provider == AIProviderName.OLLAMA:
            return bool(self.ollama_model.strip())
        if self.ai_provider == AIProviderName.OPENROUTER:
            return bool(self.openrouter_api_key or self.ai_api_key)
        if self.ai_provider == AIProviderName.AZURE_OPENAI:
            return bool(self.ai_api_key and self.ai_azure_endpoint and self.ai_azure_deployment)
        return bool(self.ai_api_key)

    def effective_provider(self) -> AIProviderName:
        # La sélection de configuration reste la source de vérité. Une clé
        # absente rend ce provider indisponible; elle ne choisit jamais un
        # autre provider ou le mode heuristique à la place.
        return self.ai_provider


class ConnectorSettings(BaseSettings):
    """Connecteurs externes — fichier `.env.connectors`."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_prefix="TESS_CONNECTOR_",
        extra="ignore",
    )

    banking_sandbox_url: str | None = None
    banking_client_id: str | None = None
    banking_client_secret: str | None = None

    maps_provider: str = "tess_local_map"
    maps_api_key: str | None = None
    nominatim_user_agent: str = "TESS-Platform/0.1"

    hospital_api_url: str | None = None
    hospital_api_key: str | None = None

    university_api_url: str | None = None
    university_api_key: str | None = None

    ecommerce_api_url: str | None = None
    ecommerce_api_key: str | None = None

    telecom_api_url: str | None = None
    telecom_api_key: str | None = None

    messaging_api_url: str | None = None
    messaging_api_key: str | None = None

    emergency_dispatch_url: str | None = None

    government_api_url: str | None = None
    government_api_key: str | None = None

    smart_home_hub_url: str | None = None
    smart_home_api_key: str | None = None

    coordination_webhook_url: str | None = None
    coordination_webhook_api_key: str | None = None


class SecuritySettings(BaseSettings):
    """Secrets transverses (hors JWT Identity) — fichier `.env.security`."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_prefix="TESS_SECURITY_",
        extra="ignore",
    )

    encryption_key: str | None = None
    webhook_signing_secret: str | None = None
    csrf_secret: str | None = None
    cors_allow_credentials: bool = True


class VoiceSettings(BaseSettings):
    """STT / TTS — Phase 9, fichier `.env.ai`."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_prefix="TESS_",
        extra="ignore",
    )

    stt_provider: str = "heuristic"
    stt_model: str = "whisper-1"
    tts_provider: str = "heuristic"
    tts_model: str = "tts-1"
    tts_voice: str = "alloy"
    tts_language_default: str = "fr-CD"


class MobileSettings(BaseSettings):
    """Référence Expo — copier vers `apps/tess-mobile/.env` (préfixe EXPO_PUBLIC_)."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_prefix="EXPO_PUBLIC_",
        extra="ignore",
    )

    api_url: str = "http://localhost:8000/api/v1"
    use_mocks: bool = True
    ws_url: str | None = None


class TessSettings:
    """Façade agrégée — accès unifié à tous les modules de configuration."""

    __slots__ = (
        "platform",
        "api",
        "identity",
        "database",
        "redis",
        "ai",
        "connectors",
        "security",
        "voice",
        "mobile",
    )

    def __init__(self) -> None:
        self.platform = PlatformSettings()
        self.api = ApiSettings()
        self.identity = IdentitySettings()
        self.database = DatabaseSettings()
        self.redis = RedisSettings()
        self.ai = AISettings()
        self.connectors = ConnectorSettings()
        self.security = SecuritySettings()
        self.voice = VoiceSettings()
        self.mobile = MobileSettings()

    @property
    def effective_ai_provider(self) -> AIProviderName:
        return self.ai.effective_provider()

    @property
    def is_mock_mode(self) -> bool:
        return self.platform.external_mode.upper() == "MOCK"

    def summary(self) -> dict[str, str | bool]:
        """Résumé non sensible pour health checks / diagnostics."""
        return {
            "env": self.platform.env,
            "external_mode": self.platform.external_mode,
            "log_level": self.platform.log_level,
            "ai_provider": self.effective_ai_provider.value,
            "ai_credentials": self.ai.has_llm_credentials(),
            "vector_backend": self.ai.vector_backend.value,
            "database_host": self.database.host,
            "redis_host": self.redis.host,
            "auth_required": self.api.auth_required,
            "mock_mode": self.is_mock_mode,
        }


@lru_cache
def get_settings() -> TessSettings:
    """Instance singleton de la configuration TESS."""
    return TessSettings()
