"""Configuration PostgreSQL et Redis via variables d'environnement."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(key, default)


@dataclass(frozen=True, slots=True)
class DatabaseSettings:
    """Paramètres de connexion PostgreSQL async."""

    host: str = field(default_factory=lambda: _env("TESS_DB_HOST", "localhost") or "localhost")
    port: int = field(default_factory=lambda: int(_env("TESS_DB_PORT", "5432") or "5432"))
    name: str = field(default_factory=lambda: _env("TESS_DB_NAME", "tess") or "tess")
    user: str = field(default_factory=lambda: _env("TESS_DB_USER", "tess") or "tess")
    password: str = field(default_factory=lambda: _env("TESS_DB_PASSWORD", "") or "")
    echo: bool = field(
        default_factory=lambda: (_env("TESS_DB_ECHO", "false") or "false").lower() == "true"
    )
    pool_size: int = field(default_factory=lambda: int(_env("TESS_DB_POOL_SIZE", "5") or "5"))
    max_overflow: int = field(
        default_factory=lambda: int(_env("TESS_DB_MAX_OVERFLOW", "10") or "10")
    )
    database_url: str | None = field(default_factory=lambda: _env("DATABASE_URL"))

    @property
    def async_url(self) -> str:
        if self.database_url:
            url = self.database_url
            if url.startswith("postgres://"):
                url = "postgresql://" + url[len("postgres://") :]
            if url.startswith("postgresql://"):
                return url.replace("postgresql://", "postgresql+asyncpg://", 1)
            if url.startswith("postgresql+asyncpg://"):
                return url
        return (
            f"postgresql+asyncpg://{self.user}:{self.password}"
            f"@{self.host}:{self.port}/{self.name}"
        )

    @property
    def sync_url(self) -> str:
        """URL synchrone pour Alembic (driver psycopg)."""
        if self.database_url:
            url = self.database_url
            if url.startswith("postgres://"):
                url = "postgresql://" + url[len("postgres://") :]
            if url.startswith("postgresql+asyncpg://"):
                return url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
            if url.startswith("postgresql://"):
                return url.replace("postgresql://", "postgresql+psycopg://", 1)
            if url.startswith("postgresql+psycopg://"):
                return url
        return (
            f"postgresql+psycopg://{self.user}:{self.password}"
            f"@{self.host}:{self.port}/{self.name}"
        )


@dataclass(frozen=True, slots=True)
class RedisSettings:
    """Paramètres Redis pour cache et état temps réel."""

    host: str = field(default_factory=lambda: _env("TESS_REDIS_HOST", "localhost") or "localhost")
    port: int = field(default_factory=lambda: int(_env("TESS_REDIS_PORT", "6379") or "6379"))
    db: int = field(default_factory=lambda: int(_env("TESS_REDIS_DB", "0") or "0"))
    password: str | None = field(default_factory=lambda: _env("TESS_REDIS_PASSWORD"))
    ssl: bool = field(
        default_factory=lambda: (_env("TESS_REDIS_SSL", "false") or "false").lower() == "true"
    )
    key_prefix: str = field(default_factory=lambda: _env("TESS_REDIS_PREFIX", "tess:") or "tess:")

    @property
    def url(self) -> str:
        scheme = "rediss" if self.ssl else "redis"
        auth = f":{self.password}@" if self.password else ""
        return f"{scheme}://{auth}{self.host}:{self.port}/{self.db}"
