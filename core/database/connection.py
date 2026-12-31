"""Gestionnaire de connexion PostgreSQL async (asyncpg + SQLAlchemy 2.0)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from core.database.config import DatabaseSettings


class DatabaseManager:
    """Cycle de vie du moteur async et des sessions SQLAlchemy."""

    def __init__(self, settings: DatabaseSettings | None = None) -> None:
        self._settings = settings or DatabaseSettings()
        self._engine: AsyncEngine | None = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None

    @property
    def settings(self) -> DatabaseSettings:
        return self._settings

    @property
    def is_connected(self) -> bool:
        return self._engine is not None

    @property
    def engine(self) -> AsyncEngine:
        if self._engine is None:
            raise RuntimeError("DatabaseManager non initialisé — appelez connect() d'abord.")
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        if self._session_factory is None:
            raise RuntimeError("DatabaseManager non initialisé — appelez connect() d'abord.")
        return self._session_factory

    def connect(self, **engine_kwargs: Any) -> None:
        """Crée le moteur async et la factory de sessions."""
        # Supabase's transaction pooler (PgBouncer) does not preserve
        # asyncpg prepared statements between backend connections.  Disable
        # asyncpg's statement cache for every pooled connection; otherwise a
        # perfectly healthy database intermittently raises
        # DuplicatePreparedStatementError under concurrent requests.
        connect_args = dict(engine_kwargs.pop("connect_args", {}) or {})
        connect_args.setdefault("statement_cache_size", 0)
        if self._settings.ssl_require:
            connect_args.setdefault("ssl", "require")
        # The API is exercised by ASGI/TestClient lifecycles that can create
        # more than one asyncio loop.  A normal asyncpg pool binds checked-out
        # connections to the loop that created them and then fails with
        # ``Future attached to a different loop`` when a later loop reuses
        # them.  NullPool is also the safe default for Supabase's transaction
        # pooler: each unit of work gets a fresh short-lived connection and no
        # connection can leak across loops.
        engine_options = dict(
            echo=self._settings.echo,
            pool_pre_ping=True,
            poolclass=NullPool,
            connect_args=connect_args,
            **engine_kwargs,
        )
        self._engine = create_async_engine(
            self._settings.async_url,
            **engine_options,
        )
        self._session_factory = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    async def disconnect(self) -> None:
        """Libère le pool de connexions."""
        if self._engine is not None:
            await self._engine.dispose()
        self._engine = None
        self._session_factory = None

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        """Context manager pour une session unitaire avec rollback automatique."""
        async with self.session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def health_check(self) -> bool:
        """Vérifie la disponibilité PostgreSQL."""
        from sqlalchemy import text

        async with self.session_factory() as session:
            await session.execute(text("SELECT 1"))
        return True


# Instance globale optionnelle — initialiser au démarrage de l'application.
db_manager = DatabaseManager()
