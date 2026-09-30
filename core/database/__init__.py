"""Couche d'accès PostgreSQL TESS."""

from core.database.base import ALL_SCHEMAS, Base
from core.database.config import DatabaseSettings, RedisSettings
from core.database.connection import DatabaseManager, db_manager
from core.database import models  # noqa: F401 — enregistre les métadonnées ORM

__all__ = [
    "ALL_SCHEMAS",
    "Base",
    "DatabaseManager",
    "DatabaseSettings",
    "RedisSettings",
    "db_manager",
    "models",
]
