"""Schéma legal — dossiers, documents et références juridiques."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database.base import SCHEMA_LEGAL, Base
from core.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class LegalCase(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "cases"
    __table_args__ = {"schema": SCHEMA_LEGAL}

    reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    case_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    jurisdiction: Mapped[str | None] = mapped_column(String(128))
    summary: Mapped[str | None] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    documents: Mapped[list["LegalDocument"]] = relationship(back_populates="case")


class LegalDocument(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "documents"
    __table_args__ = {"schema": SCHEMA_LEGAL}

    case_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_LEGAL}.cases.id", ondelete="SET NULL"),
        index=True,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    document_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_ref: Mapped[str | None] = mapped_column(String(512))
    content_hash: Mapped[str | None] = mapped_column(String(128))
    language: Mapped[str] = mapped_column(String(8), default="fr", nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)

    case: Mapped["LegalCase | None"] = relationship(back_populates="documents")


class LegalReference(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "references"
    __table_args__ = {"schema": SCHEMA_LEGAL}

    citation: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    reference_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    jurisdiction: Mapped[str | None] = mapped_column(String(128))
    effective_date: Mapped[str | None] = mapped_column(String(32))
    source_url: Mapped[str | None] = mapped_column(String(512))
    content_ref: Mapped[str | None] = mapped_column(String(512))
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
