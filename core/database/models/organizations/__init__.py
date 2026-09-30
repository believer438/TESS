"""Schéma organizations — organisations, membres, rôles organisationnels."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database.base import SCHEMA_ORGANIZATIONS, Base
from core.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Organization(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "organizations"
    __table_args__ = {"schema": SCHEMA_ORGANIZATIONS}

    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    org_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    location: Mapped[dict | None] = mapped_column(JSONB)
    contacts: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)

    memberships: Mapped[list["Membership"]] = relationship(back_populates="organization")
    roles: Mapped[list["OrganizationRole"]] = relationship(back_populates="organization")


class OrganizationRole(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "organization_roles"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_org_roles_org_slug"),
        {"schema": SCHEMA_ORGANIZATIONS},
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_ORGANIZATIONS}.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    permissions: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    organization: Mapped["Organization"] = relationship(back_populates="roles")


class Membership(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_org_memberships_org_user"),
        {"schema": SCHEMA_ORGANIZATIONS},
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_ORGANIZATIONS}.organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    organization_role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_ORGANIZATIONS}.organization_roles.id", ondelete="SET NULL"),
    )
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

    organization: Mapped["Organization"] = relationship(back_populates="memberships")
