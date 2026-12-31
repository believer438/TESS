"""Configuration PostgreSQL et Redis via variables d'environnement."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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


def _set_url_query_parameter(url: str, key: str, value: str, *, replace: str | None = None) -> str:
    """Set a query parameter without rebuilding URL credentials."""
    parts = urlsplit(url)
    query = [(name, item) for name, item in parse_qsl(parts.query, keep_blank_values=True) if name != key]
    if replace is not None:
        query = [(name, item) for name, item in query if name != replace]
    query.append((key, value))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _remove_url_query_parameters(url: str, *keys: str) -> str:
    parts = urlsplit(url)
    query = [(name, item) for name, item in parse_qsl(parts.query, keep_blank_values=True) if name not in keys]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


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
    ssl_require: bool = field(
        default_factory=lambda: (_env("TESS_DB_SSL_REQUIRE", "false") or "false").lower() == "true"
    )

    @property
    def async_url(self) -> str:
        if self.database_url:
            url = self.database_url
            if url.startswith("postgres://"):
                url = "postgresql://" + url[len("postgres://") :]
            if url.startswith("postgresql+asyncpg://"):
                async_url = url
            elif url.startswith("postgresql://"):
                async_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
            else:
                async_url = ""
            if async_url:
                query = dict(parse_qsl(urlsplit(async_url).query, keep_blank_values=True))
                if self.ssl_require:
                    # SSL is supplied once through asyncpg connect_args; a
                    # duplicate URL + keyword parameter raises a client error.
                    return _remove_url_query_parameters(async_url, "ssl", "sslmode")
                if "sslmode" in query and "ssl" not in query:
                    return _set_url_query_parameter(async_url, "ssl", query["sslmode"], replace="sslmode")
                return async_url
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
                url = url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
            elif url.startswith("postgresql://"):
                url = url.replace("postgresql://", "postgresql+psycopg://", 1)
            elif not url.startswith("postgresql+psycopg://"):
                url = ""
            if url:
                if self.ssl_require:
                    url = _set_url_query_parameter(url, "sslmode", "require")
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
