"""Persistance PostgreSQL du registre d'écosystème."""

from __future__ import annotations

import json
from sqlalchemy import text

from core.database.connection import DatabaseManager
from core.ecosystem.service import ActorProfile, OrganizationProfile, ServiceGap, TerritoryProfile


class PostgresEcosystemStore:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    async def save_actor(self, actor: ActorProfile) -> None:
        async with self.db.session() as session:
            await session.execute(text("""INSERT INTO core.ecosystem_records (record_id, tenant_id, record_type, status, payload, created_at, updated_at)
                VALUES (:id,:tenant,'ACTOR',:status,CAST(:payload AS jsonb),:created,:updated)
                ON CONFLICT (record_id) DO UPDATE SET status=EXCLUDED.status,payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at"""), {
                "id": actor.actor_id, "tenant": actor.tenant_id, "status": actor.identity_status.value,
                "payload": json.dumps(actor.model_dump(mode="json")), "created": actor.created_at, "updated": actor.updated_at,
            })

    async def list_actors(self, tenant_id: str, include_public: bool = True) -> list[ActorProfile]:
        async with self.db.session() as session:
            query = "SELECT payload FROM core.ecosystem_records WHERE tenant_id=:tenant AND record_type='ACTOR' ORDER BY updated_at DESC"
            params = {"tenant": tenant_id}
            if include_public:
                query = "SELECT payload FROM core.ecosystem_records WHERE tenant_id IN (:tenant, 'public') AND record_type='ACTOR' ORDER BY updated_at DESC"
            result = await session.execute(text(query), params)
            return [ActorProfile.model_validate(payload) for payload in result.scalars().all()]

    async def save_organization(self, organization: OrganizationProfile) -> None:
        await self._save_entity(
            organization.organization_id, organization.tenant_id, "ORGANIZATION",
            organization.status.value, organization.model_dump(mode="json"), organization.created_at, organization.updated_at,
        )

    async def list_organizations(self, tenant_id: str, include_public: bool = True) -> list[OrganizationProfile]:
        return [OrganizationProfile.model_validate(item) for item in await self._list_entities(tenant_id, "ORGANIZATION", include_public)]

    async def save_territory(self, territory: TerritoryProfile) -> None:
        await self._save_entity(
            territory.territory_id, territory.tenant_id, "TERRITORY",
            territory.status.value, territory.model_dump(mode="json"), territory.created_at, territory.updated_at,
        )

    async def list_territories(self, tenant_id: str, include_public: bool = True) -> list[TerritoryProfile]:
        return [TerritoryProfile.model_validate(item) for item in await self._list_entities(tenant_id, "TERRITORY", include_public)]

    async def _save_entity(self, record_id: str, tenant_id: str, record_type: str, status: str, payload: dict, created_at: object, updated_at: object) -> None:
        async with self.db.session() as session:
            await session.execute(text("""INSERT INTO core.ecosystem_records (record_id, tenant_id, record_type, status, payload, created_at, updated_at)
                VALUES (:id,:tenant,:type,:status,CAST(:payload AS jsonb),:created,:updated)
                ON CONFLICT (record_id) DO UPDATE SET status=EXCLUDED.status,payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at"""), {
                "id": record_id, "tenant": tenant_id, "type": record_type, "status": status,
                "payload": json.dumps(payload), "created": created_at, "updated": updated_at,
            })

    async def _list_entities(self, tenant_id: str, record_type: str, include_public: bool) -> list[dict]:
        query = "SELECT payload FROM core.ecosystem_records WHERE tenant_id=:tenant AND record_type=:type ORDER BY updated_at DESC"
        params = {"tenant": tenant_id, "type": record_type}
        if include_public:
            query = "SELECT payload FROM core.ecosystem_records WHERE tenant_id IN (:tenant, 'public') AND record_type=:type ORDER BY updated_at DESC"
        async with self.db.session() as session:
            result = await session.execute(text(query), params)
            return list(result.scalars().all())

    async def save_gap(self, gap: ServiceGap) -> None:
        async with self.db.session() as session:
            await session.execute(text("""INSERT INTO core.ecosystem_records (record_id, tenant_id, record_type, status, payload, created_at, updated_at)
                VALUES (:id,:tenant,'SERVICE_GAP',:status,CAST(:payload AS jsonb),:created,:updated)
                ON CONFLICT (record_id) DO UPDATE SET status=EXCLUDED.status,payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at"""), {
                "id": gap.gap_id, "tenant": gap.tenant_id, "status": gap.status.value,
                "payload": json.dumps(gap.model_dump(mode="json")), "created": gap.detected_at, "updated": gap.updated_at,
            })

    async def list_gaps(self, tenant_id: str, status: str | None = None) -> list[ServiceGap]:
        query = "SELECT payload FROM core.ecosystem_records WHERE tenant_id=:tenant AND record_type='SERVICE_GAP'"
        params = {"tenant": tenant_id}
        if status:
            query += " AND status=:status"
            params["status"] = status
        query += " ORDER BY updated_at DESC"
        async with self.db.session() as session:
            result = await session.execute(text(query), params)
            return [ServiceGap.model_validate(payload) for payload in result.scalars().all()]


__all__ = ["PostgresEcosystemStore"]
