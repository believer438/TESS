"""Schéma geo — lieux, routes, bâtiments, repères, observations."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database.base import SCHEMA_GEO, Base
from core.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Place(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "places"
    __table_args__ = {"schema": SCHEMA_GEO}

    name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    place_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(128), index=True)
    country_code: Mapped[str] = mapped_column(String(2), default="CD", nullable=False)
    geometry: Mapped[dict | None] = mapped_column(JSONB)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)

    observations: Mapped[list["Observation"]] = relationship(back_populates="place")


class Road(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "roads"
    __table_args__ = {"schema": SCHEMA_GEO}

    name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    road_type: Mapped[str | None] = mapped_column(String(64))
    geometry: Mapped[dict] = mapped_column(JSONB, nullable=False)
    city: Mapped[str | None] = mapped_column(String(128), index=True)
    is_one_way: Mapped[bool | None] = mapped_column(default=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)


class Building(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "buildings"
    __table_args__ = {"schema": SCHEMA_GEO}

    name: Mapped[str | None] = mapped_column(String(256))
    building_type: Mapped[str | None] = mapped_column(String(64), index=True)
    place_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_GEO}.places.id", ondelete="SET NULL"),
        index=True,
    )
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    footprint: Mapped[dict | None] = mapped_column(JSONB)
    floors: Mapped[int | None] = mapped_column()
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)


class Landmark(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "landmarks"
    __table_args__ = {"schema": SCHEMA_GEO}

    name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)


class Observation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "observations"
    __table_args__ = {"schema": SCHEMA_GEO}

    place_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_GEO}.places.id", ondelete="SET NULL"),
        index=True,
    )
    observer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    observation_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="user", nullable=False)

    place: Mapped["Place | None"] = relationship(back_populates="observations")


class PlaceRelation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Relation vérifiée entre deux nœuds persistants du modèle territorial."""

    __tablename__ = "place_relations"
    __table_args__ = {"schema": SCHEMA_GEO}

    source_place_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_GEO}.places.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_place_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_GEO}.places.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    relation: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
