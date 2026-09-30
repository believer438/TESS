"""Schéma audit — journal d'audit immuable (aligné AuditLogger)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import SCHEMA_AUDIT, Base


class AuditLog(Base):
    """Entrée d'audit append-only — schéma who/what/when/agent/tool/result."""

    __tablename__ = "audit_logs"
    __table_args__ = {"schema": SCHEMA_AUDIT}

    audit_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    who: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    what: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    where_location: Mapped[str] = mapped_column(Text, nullable=False)
    why_reason: Mapped[str] = mapped_column(Text, nullable=False)
    which_agent: Mapped[str | None] = mapped_column(String(128), index=True)
    which_tool: Mapped[str | None] = mapped_column(String(128))
    result_status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    request_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False, default="", index=True)
    mission_id: Mapped[str | None] = mapped_column(String(128), index=True)
    policy_id: Mapped[str | None] = mapped_column(String(128))
    authorization_id: Mapped[str | None] = mapped_column(String(128))
    metadata_json: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
