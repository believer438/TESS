"""Comptes connectés — références de credentials uniquement, jamais de secrets en clair."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database.models.identity import ConnectedAccount

from ..mappers import as_uuid, to_connected_account_response
from ..schemas import ConnectedAccountCreateRequest, ConnectedAccountResponse


class ConnectedAccountService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def connect(
        self,
        user_id: str,
        payload: ConnectedAccountCreateRequest,
    ) -> ConnectedAccountResponse:
        existing = await self._find_existing(user_id, payload.provider, payload.external_account_id)
        if existing:
            existing.scopes = payload.scopes or existing.scopes
            if payload.credential_reference:
                existing.access_token_ref = payload.credential_reference
            existing.expires_at = None
            await self._db.flush()
            return to_connected_account_response(existing)

        account = ConnectedAccount(
            user_id=as_uuid(user_id),
            provider=payload.provider,
            provider_account_id=payload.external_account_id,
            access_token_ref=payload.credential_reference,
            scopes=payload.scopes,
        )
        self._db.add(account)
        await self._db.flush()
        return to_connected_account_response(account)

    async def list_accounts(self, user_id: str) -> list[ConnectedAccountResponse]:
        result = await self._db.execute(
            select(ConnectedAccount)
            .where(ConnectedAccount.user_id == as_uuid(user_id))
            .order_by(ConnectedAccount.created_at.desc())
        )
        accounts = [
            a
            for a in result.scalars().all()
            if not a.expires_at or a.expires_at > datetime.now(UTC)
        ]
        return [to_connected_account_response(a) for a in accounts]

    async def disconnect(self, user_id: str, connected_account_id: str) -> bool:
        result = await self._db.execute(
            update(ConnectedAccount)
            .where(
                ConnectedAccount.id == as_uuid(connected_account_id),
                ConnectedAccount.user_id == as_uuid(user_id),
            )
            .values(expires_at=datetime.now(UTC))
        )
        return result.rowcount > 0

    async def _find_existing(
        self, user_id: str, provider: str, external_account_id: str
    ) -> ConnectedAccount | None:
        result = await self._db.execute(
            select(ConnectedAccount).where(
                ConnectedAccount.user_id == as_uuid(user_id),
                ConnectedAccount.provider == provider,
                ConnectedAccount.provider_account_id == external_account_id,
            )
        )
        return result.scalar_one_or_none()
