"""Enregistrement et suivi des appareils."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database.models.identity import Device

from ..mappers import as_uuid, to_device_response
from ..schemas import DeviceRegisterRequest, DeviceResponse


class DeviceService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def register_device(
        self,
        user_id: str,
        payload: DeviceRegisterRequest,
    ) -> Device:
        if payload.fingerprint:
            existing = await self._find_by_fingerprint(user_id, payload.fingerprint)
            if existing:
                existing.platform = payload.platform or existing.platform
                existing.last_seen_at = datetime.now(UTC)
                existing.is_trusted = True
                await self._db.flush()
                return existing

        device = Device(
            user_id=as_uuid(user_id),
            device_type=payload.device_type,
            platform=payload.platform,
            fingerprint=payload.fingerprint,
            last_seen_at=datetime.now(UTC),
            is_trusted=True,
        )
        self._db.add(device)
        await self._db.flush()
        return device

    async def list_devices(self, user_id: str) -> list[DeviceResponse]:
        result = await self._db.execute(
            select(Device)
            .where(Device.user_id == as_uuid(user_id))
            .order_by(Device.last_seen_at.desc().nullslast())
        )
        return [to_device_response(d) for d in result.scalars().all()]

    async def revoke_device(self, user_id: str, device_id: str) -> bool:
        result = await self._db.execute(
            select(Device).where(
                Device.id == as_uuid(device_id),
                Device.user_id == as_uuid(user_id),
            )
        )
        device = result.scalar_one_or_none()
        if not device:
            return False
        await self._db.delete(device)
        await self._db.flush()
        return True

    async def _find_by_fingerprint(self, user_id: str, fingerprint: str) -> Device | None:
        result = await self._db.execute(
            select(Device).where(
                Device.user_id == as_uuid(user_id),
                Device.fingerprint == fingerprint,
            )
        )
        return result.scalar_one_or_none()
