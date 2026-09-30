"""Gestion des consentements utilisateur."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database.models.identity import Consent

from ..mappers import as_uuid, to_consent_response
from ..schemas import ConsentGrantRequest, ConsentResponse


class ConsentService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def grant(self, user_id: str, payload: ConsentGrantRequest) -> ConsentResponse:
        now = datetime.now(UTC)
        consent = Consent(
            user_id=as_uuid(user_id),
            consent_type=payload.consent_type,
            granted=True,
            granted_at=now,
            metadata_={
                "scope": payload.scope,
                "purpose": payload.purpose,
                **({"expires_at": payload.expires_at.isoformat()} if payload.expires_at else {}),
                **payload.metadata,
            },
        )
        self._db.add(consent)
        await self._db.flush()
        return to_consent_response(consent)

    async def list_consents(self, user_id: str) -> list[ConsentResponse]:
        result = await self._db.execute(
            select(Consent)
            .where(Consent.user_id == as_uuid(user_id), Consent.granted.is_(True))
            .order_by(Consent.granted_at.desc())
        )
        return [to_consent_response(c) for c in result.scalars().all() if c.revoked_at is None]

    async def revoke(self, user_id: str, consent_id: str) -> bool:
        now = datetime.now(UTC)
        result = await self._db.execute(
            update(Consent)
            .where(
                Consent.id == as_uuid(consent_id),
                Consent.user_id == as_uuid(user_id),
                Consent.granted.is_(True),
                Consent.revoked_at.is_(None),
            )
            .values(granted=False, revoked_at=now)
        )
        return result.rowcount > 0
