"""Base déclarative et registre des schémas PostgreSQL."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base ORM commune à tous les domaines TESS."""


# Schémas PostgreSQL — séparation stricte par domaine métier.
SCHEMA_IDENTITY = "identity"
SCHEMA_CORE = "core"
SCHEMA_SECURITY = "security"
SCHEMA_ORGANIZATIONS = "organizations"
SCHEMA_AUDIT = "audit"
SCHEMA_GEO = "geo"
SCHEMA_LEGAL = "legal"
SCHEMA_COMMERCE = "commerce"
SCHEMA_DEVICES = "devices"

ALL_SCHEMAS: tuple[str, ...] = (
    SCHEMA_IDENTITY,
    SCHEMA_CORE,
    SCHEMA_SECURITY,
    SCHEMA_ORGANIZATIONS,
    SCHEMA_AUDIT,
    SCHEMA_GEO,
    SCHEMA_LEGAL,
    SCHEMA_COMMERCE,
    SCHEMA_DEVICES,
)
