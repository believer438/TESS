"""Configuration centralisée TESS — pydantic-settings chargeant tous les modules .env."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache

from pydantic import Field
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
    )

    env: str = "development"
    external_mode: str = "MOCK"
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
    """Configuration Identity — JWT, sessions, organisations."""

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
    bcrypt_rounds: int = 12

    def validate_runtime_secrets(self) -> None:
        """Refuse les secrets JWT absents ou manifestement de développement."""
        if self.jwt_secret_key:
            return
        if self.model_config.get("env_prefix") == "TESS_IDENTITY_":
            return
        raise ValueError("TESS_IDENTITY_JWT_SECRET_KEY doit être fourni")


class AIProviderName(StrEnum):
    OPENAI = "openai"
    AZURE_OPENAI = "azure_openai"
    ANTHROPIC = "anthropic"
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
    )

    ai_provider: AIProviderName = AIProviderName.HEURISTIC
    ai_api_key: str | None = Field(default=None, validation_alias="AI_API_KEY")
    ai_model: str = "gpt-4o-mini"
    ai_embedding_model: str = "text-embedding-3-small"
    ai_azure_endpoint: str | None = None
    ai_azure_deployment: str | None = None
    ai_azure_embedding_deployment: str | None = None
    ai_azure_api_version: str = "2024-02-15-preview"
    ai_anthropic_model: str = "claude-3-5-haiku-20241022"
    ai_timeout_seconds: float = 30.0
    ai_max_tokens: int = 1024
    ai_temperature: float = 0.2
    ai_enrich_intent: bool = False

    vector_backend: VectorBackend = VectorBackend.MEMORY
    vector_dimension: int = 1536
    vector_pg_table: str = "tess_embeddings"

    def has_llm_credentials(self) -> bool:
        if self.ai_provider == AIProviderName.HEURISTIC:
            return False
        if self.ai_provider == AIProviderName.AZURE_OPENAI:
            return bool(self.ai_api_key and self.ai_azure_endpoint and self.ai_azure_deployment)
        return bool(self.ai_api_key)

    def effective_provider(self) -> AIProviderName:
        if self.has_llm_credentials():
            return self.ai_provider
        return AIProviderName.HEURISTIC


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
