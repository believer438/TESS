"""Session PostgreSQL async — délègue au DatabaseManager central."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from core.database import db_manager
from core.database.base import Base

__all__ = ["Base", "db_manager", "get_db"]


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dépendance FastAPI — une session par requête."""
    async with db_manager.session() as session:
        yield session
