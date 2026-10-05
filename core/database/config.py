"""Configuration PostgreSQL et Redis via variables d'environnement."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values


def _file_env() -> dict[str, str]:
    """Charge les fichiers `.env` modulaires sans écraser l'environnement.

    Les settings Pydantic chargent déjà ces fichiers, mais ce module utilise
    des dataclasses pour rester indépendant. Sans cette lecture, DATABASE_URL
    était ignorée et le runtime retombait silencieusement sur localhost.
    """
    root = Path(__file__).resolve().parents[2]
    values: dict[str, str] = {}
    for name in (".env", ".env.database"):
        path = root / name
        if path.is_file():
            values.update({key: value for key, value in dotenv_values(path).items() if value is not None})
    return values


_DOTENV_VALUES = _file_env()


def _env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(key, _DOTENV_VALUES.get(key, default))


def _database_url_part(part: str, fallback: str) -> str:
    """Expose accurate diagnostics when DATABASE_URL is the source of truth."""
    raw = _env("DATABASE_URL")
    if not raw:
        return fallback
    parsed = urlsplit(raw.replace("postgres://", "postgresql://", 1))
    value = getattr(parsed, part, None)
    return str(value) if value not in (None, "") else fallback


@dataclass(frozen=True, slots=True)
class DatabaseSettings:
    """Paramètres de connexion PostgreSQL async."""

    host: str = field(default_factory=lambda: _env("TESS_DB_HOST") or _database_url_part("hostname", "localhost"))
    port: int = field(default_factory=lambda: int(_env("TESS_DB_PORT") or _database_url_part("port", "5432")))
    name: str = field(default_factory=lambda: _env("TESS_DB_NAME") or _database_url_part("path", "/tess").lstrip("/") or "tess")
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
