"""Schéma devices — registre IoT/plateforme (distinct des appareils utilisateur identity)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database.base import SCHEMA_DEVICES, Base
from core.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class DeviceRegistry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Appareil IoT ou intégration matérielle enregistré sur la plateforme."""

    __tablename__ = "device_registry"
    __table_args__ = {"schema": SCHEMA_DEVICES}

    serial_number: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    device_class: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    manufacturer: Mapped[str | None] = mapped_column(String(128))
    model: Mapped[str | None] = mapped_column(String(128))
    firmware_version: Mapped[str | None] = mapped_column(String(64))
    organization_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    status: Mapped[str] = mapped_column(String(32), default="registered", nullable=False)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    location: Mapped[dict | None] = mapped_column(JSONB)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)

    capabilities: Mapped[list["DeviceCapability"]] = relationship(back_populates="device")
    telemetry: Mapped[list["DeviceTelemetry"]] = relationship(back_populates="device")


class DeviceCapability(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "device_capabilities"
    __table_args__ = {"schema": SCHEMA_DEVICES}

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_DEVICES}.device_registry.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    capability: Mapped[str] = mapped_column(String(64), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(default=True, nullable=False)

    device: Mapped["DeviceRegistry"] = relationship(back_populates="capabilities")


class DeviceTelemetry(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "device_telemetry"
    __table_args__ = {"schema": SCHEMA_DEVICES}

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA_DEVICES}.device_registry.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    metric: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32))

    device: Mapped["DeviceRegistry"] = relationship(back_populates="telemetry")
