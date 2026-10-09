"""Registre d'écosystème vérifié.

Le registre ne déduit jamais une responsabilité à partir d'un mot-clé. Les
résultats utilisables pour une coordination sont limités aux profils dont
l'identité/responsabilité est explicitement VERIFIED ou ACTIVE.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field


class ActorStatus(StrEnum):
    CLAIMED = "CLAIMED"
    VERIFIED = "VERIFIED"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"


class ServiceGapStatus(StrEnum):
    OPEN = "OPEN"
    PARTIALLY_RESOLVED = "PARTIALLY_RESOLVED"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class ContactChannel(BaseModel):
    channel: str = Field(min_length=1, max_length=64)
    address: str = Field(min_length=1, max_length=512)
    verified: bool = False
    available: bool = True
    source: str | None = None
    verified_at: datetime | None = None
    expires_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def currently_verified(self) -> bool:
        now = datetime.now(UTC)
        expiry = self.expires_at
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=UTC)
        return self.verified and self.available and (expiry is None or expiry > now)


class ResponsibilityAssignment(BaseModel):
    responsibility: str = Field(min_length=1, max_length=256)
    territory_id: str | None = None
    organization_id: str | None = None
    status: ActorStatus = ActorStatus.CLAIMED
    evidence: dict[str, Any] = Field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return self.status in {ActorStatus.VERIFIED, ActorStatus.ACTIVE}


class OrganizationProfile(BaseModel):
    organization_id: str = Field(default_factory=lambda: f"org_{uuid4().hex[:16]}")
    tenant_id: str = "default"
    name: str = Field(min_length=1, max_length=256)
    organization_type: str = "ORGANIZATION"
    status: ActorStatus = ActorStatus.CLAIMED
    capabilities: list[str] = Field(default_factory=list)
    territory_ids: list[str] = Field(default_factory=list)
    channels: list[ContactChannel] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class TerritoryProfile(BaseModel):
    territory_id: str = Field(default_factory=lambda: f"territory_{uuid4().hex[:16]}")
    tenant_id: str = "default"
    name: str = Field(min_length=1, max_length=256)
    level: str = "LOCAL"
    parent_id: str | None = None
    status: ActorStatus = ActorStatus.CLAIMED
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ActorProfile(BaseModel):
    actor_id: str = Field(default_factory=lambda: f"actor_{uuid4().hex[:16]}")
    tenant_id: str = "default"
    account_id: str | None = None
    display_name: str = Field(min_length=1, max_length=256)
    actor_type: str = Field(default="PERSON", max_length=64)
    identity_status: ActorStatus = ActorStatus.CLAIMED
    responsibilities: list[str] = Field(default_factory=list)
    organizations: list[str] = Field(default_factory=list)
    organization_ids: list[str] = Field(default_factory=list)
    responsibility_assignments: list[ResponsibilityAssignment] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    territories: list[str] = Field(default_factory=list)
    channels: list[ContactChannel] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    availability: dict[str, Any] = Field(default_factory=dict)
    source: str = "registry"
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def coordination_eligible(self) -> bool:
        return self.identity_status in {ActorStatus.VERIFIED, ActorStatus.ACTIVE}


class ServiceGap(BaseModel):
    gap_id: str = Field(default_factory=lambda: f"gap_{uuid4().hex[:16]}")
    tenant_id: str = "default"
    case_id: str | None = None
    capability: str = Field(min_length=1, max_length=256)
    territory: str | None = Field(default=None, max_length=256)
    priority: str = "P2"
    status: ServiceGapStatus = ServiceGapStatus.OPEN
    detected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    resolved_actor_ids: list[str] = Field(default_factory=list)
    resolved_organization_ids: list[str] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class EcosystemStore(Protocol):
    async def save_actor(self, actor: ActorProfile) -> None: ...
    async def list_actors(self, tenant_id: str, include_public: bool = True) -> list[ActorProfile]: ...
    async def save_organization(self, organization: OrganizationProfile) -> None: ...
    async def list_organizations(self, tenant_id: str, include_public: bool = True) -> list[OrganizationProfile]: ...
    async def save_territory(self, territory: TerritoryProfile) -> None: ...
    async def list_territories(self, tenant_id: str, include_public: bool = True) -> list[TerritoryProfile]: ...
    async def save_gap(self, gap: ServiceGap) -> None: ...
    async def list_gaps(self, tenant_id: str, status: str | None = None) -> list[ServiceGap]: ...


class EcosystemRegistry:
    """Façade unique du registre, avec store durable ou fallback local explicite."""

    def __init__(self, store: EcosystemStore | None = None) -> None:
        self.store = store
        self._actors: dict[str, ActorProfile] = {}
        self._organizations: dict[str, OrganizationProfile] = {}
        self._territories: dict[str, TerritoryProfile] = {}
        self._gaps: dict[str, ServiceGap] = {}
        self._lock = asyncio.Lock()

    async def register_actor(self, actor: ActorProfile) -> ActorProfile:
        actor.updated_at = datetime.now(UTC)
        async with self._lock:
            if self.store:
                await self.store.save_actor(actor)
            else:
                self._actors[actor.actor_id] = actor
        await self._reconcile_gaps(actor)
        return actor

    async def register_organization(self, organization: OrganizationProfile) -> OrganizationProfile:
        organization.updated_at = datetime.now(UTC)
        async with self._lock:
            if self.store:
                await self.store.save_organization(organization)
            else:
                self._organizations[organization.organization_id] = organization
        await self._reconcile_organization_gaps(organization)
        return organization

    async def list_organizations(self, tenant_id: str = "default", *, include_public: bool = True) -> list[OrganizationProfile]:
        async with self._lock:
            if self.store:
                return await self.store.list_organizations(tenant_id, include_public=include_public)
            scopes = {tenant_id, "public"} if include_public else {tenant_id}
            return [item for item in self._organizations.values() if item.tenant_id in scopes]

    async def find_capable_organizations(
        self,
        *,
        tenant_id: str = "default",
        capability: str | None = None,
        territory: str | None = None,
    ) -> list[OrganizationProfile]:
        """Discover verified organizations without implying contact execution."""
        organizations = await self.list_organizations(tenant_id)
        eligible = {ActorStatus.VERIFIED, ActorStatus.ACTIVE}

        def matches(organization: OrganizationProfile) -> bool:
            if organization.status not in eligible:
                return False
            if capability and capability.casefold() not in {
                item.casefold() for item in organization.capabilities
            }:
                return False
            if territory and territory.casefold() not in {
                item.casefold() for item in organization.territory_ids
            }:
                return False
            return any(channel.currently_verified for channel in organization.channels)

        return [organization for organization in organizations if matches(organization)]

    async def review_organization(self, organization_id: str, *, tenant_id: str, status: ActorStatus, reviewer_id: str, evidence: dict[str, Any] | None = None, include_public: bool = False) -> OrganizationProfile | None:
        if status not in {ActorStatus.VERIFIED, ActorStatus.ACTIVE, ActorStatus.SUSPENDED, ActorStatus.REVOKED}:
            raise ValueError("statut de revue invalide")
        organization = next((item for item in await self.list_organizations(tenant_id, include_public=include_public) if item.organization_id == organization_id), None)
        if organization is None:
            return None
        organization.status = status
        organization.updated_at = datetime.now(UTC)
        organization.metadata = {**organization.metadata, "last_review": {"reviewer_id": reviewer_id, "status": status.value, "evidence": evidence or {}, "reviewed_at": organization.updated_at.isoformat()}}
        async with self._lock:
            if self.store:
                await self.store.save_organization(organization)
            else:
                self._organizations[organization.organization_id] = organization
        await self._reconcile_organization_gaps(organization)
        return organization

    async def register_territory(self, territory: TerritoryProfile) -> TerritoryProfile:
        territory.updated_at = datetime.now(UTC)
        async with self._lock:
            if self.store:
                await self.store.save_territory(territory)
            else:
                self._territories[territory.territory_id] = territory
        return territory

    async def list_territories(self, tenant_id: str = "default", *, include_public: bool = True) -> list[TerritoryProfile]:
        async with self._lock:
            if self.store:
                return await self.store.list_territories(tenant_id, include_public=include_public)
            scopes = {tenant_id, "public"} if include_public else {tenant_id}
            return [item for item in self._territories.values() if item.tenant_id in scopes]

    async def review_territory(self, territory_id: str, *, tenant_id: str, status: ActorStatus, reviewer_id: str, evidence: dict[str, Any] | None = None, include_public: bool = False) -> TerritoryProfile | None:
        if status not in {ActorStatus.VERIFIED, ActorStatus.ACTIVE, ActorStatus.SUSPENDED, ActorStatus.REVOKED}:
            raise ValueError("statut de revue invalide")
        territory = next((item for item in await self.list_territories(tenant_id, include_public=include_public) if item.territory_id == territory_id), None)
        if territory is None:
            return None
        territory.status = status
        territory.updated_at = datetime.now(UTC)
        territory.metadata = {**territory.metadata, "last_review": {"reviewer_id": reviewer_id, "status": status.value, "evidence": evidence or {}, "reviewed_at": territory.updated_at.isoformat()}}
        async with self._lock:
            if self.store:
                await self.store.save_territory(territory)
            else:
                self._territories[territory.territory_id] = territory
        return territory

    async def list_actors(self, tenant_id: str = "default", *, include_public: bool = True) -> list[ActorProfile]:
        async with self._lock:
            if self.store:
                return await self.store.list_actors(tenant_id, include_public=include_public)
            scopes = {tenant_id, "public"} if include_public else {tenant_id}
            return [a for a in self._actors.values() if a.tenant_id in scopes]

    async def review_actor(
        self,
        actor_id: str,
        *,
        tenant_id: str,
        status: ActorStatus,
        reviewer_id: str,
        evidence: dict[str, Any] | None = None,
        include_public: bool = False,
    ) -> ActorProfile | None:
        """Change le niveau de confiance avec une trace de revue explicite."""
        if status not in {ActorStatus.VERIFIED, ActorStatus.ACTIVE, ActorStatus.SUSPENDED, ActorStatus.REVOKED}:
            raise ValueError("statut de revue invalide")
        actors = await self.list_actors(tenant_id, include_public=include_public)
        actor = next((item for item in actors if item.actor_id == actor_id), None)
        if actor is None:
            return None
        actor.identity_status = status
        actor.updated_at = datetime.now(UTC)
        actor.metadata = {
            **actor.metadata,
            "last_review": {
                "reviewer_id": reviewer_id,
                "status": status.value,
                "evidence": evidence or {},
                "reviewed_at": actor.updated_at.isoformat(),
            },
        }
        async with self._lock:
            if self.store:
                await self.store.save_actor(actor)
            else:
                self._actors[actor.actor_id] = actor
        if actor.coordination_eligible:
            await self._reconcile_gaps(actor)
        return actor

    async def snapshot(self, tenant_id: str = "default") -> dict[str, Any]:
        """Contexte non sensible transmis au LLM pour orienter la découverte."""
        actors = await self.list_actors(tenant_id)
        organizations = await self.list_organizations(tenant_id)
        territories = await self.list_territories(tenant_id)
        gaps = await self.list_gaps(tenant_id)
        eligible = [actor for actor in actors if actor.coordination_eligible]
        eligible_organizations = [
            organization
            for organization in organizations
            if organization.status in {ActorStatus.VERIFIED, ActorStatus.ACTIVE}
            and any(channel.currently_verified for channel in organization.channels)
        ]
        return {
            "registry_available": True,
            "verified_actor_count": len(eligible),
            "verified_organization_count": sum(item.status in {ActorStatus.VERIFIED, ActorStatus.ACTIVE} for item in organizations),
            "verified_territory_count": sum(item.status in {ActorStatus.VERIFIED, ActorStatus.ACTIVE} for item in territories),
            "claimed_actor_count": sum(actor.identity_status == ActorStatus.CLAIMED for actor in actors),
            "open_service_gap_count": sum(gap.status == ServiceGapStatus.OPEN for gap in gaps),
            "verified_capabilities": sorted({
                cap
                for actor in eligible
                for cap in actor.capabilities
            } | {
                cap
                for organization in eligible_organizations
                for cap in organization.capabilities
            }),
            "verified_territories": sorted({
                territory
                for actor in eligible
                for territory in actor.territories
            } | {
                territory
                for organization in eligible_organizations
                for territory in organization.territory_ids
            }),
            "open_gaps": [
                {"gap_id": gap.gap_id, "capability": gap.capability, "territory": gap.territory, "priority": gap.priority}
                for gap in gaps if gap.status == ServiceGapStatus.OPEN
            ][:20],
        }

    async def find_capable_actors(
        self,
        *,
        tenant_id: str = "default",
        capability: str | None = None,
        territory: str | None = None,
        responsibility: str | None = None,
    ) -> list[ActorProfile]:
        actors = await self.list_actors(tenant_id)
        def matches(actor: ActorProfile) -> bool:
            if not actor.coordination_eligible:
                return False
            if capability and capability.lower() not in {x.lower() for x in actor.capabilities}:
                return False
            # The legacy ``responsibilities`` list is descriptive metadata,
            # not proof of an assigned role.  Only an explicit assignment
            # whose own status is VERIFIED/ACTIVE may authorize discovery or
            # coordination for a responsibility.
            valid_responsibilities = {
                item.responsibility.lower()
                for item in actor.responsibility_assignments
                if item.usable
            }
            if responsibility and responsibility.lower() not in valid_responsibilities:
                return False
            if territory and territory.lower() not in {x.lower() for x in actor.territories}:
                return False
            return any(channel.currently_verified for channel in actor.channels)
        return [actor for actor in actors if matches(actor)]

    async def ensure_service_gap(
        self,
        *,
        tenant_id: str = "default",
        case_id: str | None,
        capability: str,
        territory: str | None,
        priority: str = "P2",
        context: dict[str, Any] | None = None,
    ) -> ServiceGap:
        existing = await self.list_gaps(tenant_id=tenant_id, status=ServiceGapStatus.OPEN.value)
        for gap in existing:
            if gap.capability.casefold() == capability.casefold() and gap.territory == territory and gap.case_id == case_id:
                return gap
        gap = ServiceGap(tenant_id=tenant_id, case_id=case_id, capability=capability, territory=territory, priority=priority, context=context or {})
        async with self._lock:
            if self.store:
                await self.store.save_gap(gap)
            else:
                self._gaps[gap.gap_id] = gap
        return gap

    async def list_gaps(self, tenant_id: str = "default", status: str | None = None) -> list[ServiceGap]:
        async with self._lock:
            if self.store:
                return await self.store.list_gaps(tenant_id, status)
            return [g for g in self._gaps.values() if g.tenant_id == tenant_id and (status is None or g.status.value == status)]

    async def _reconcile_gaps(self, actor: ActorProfile) -> None:
        if not actor.coordination_eligible:
            return
        gaps = await self.list_gaps(actor.tenant_id, ServiceGapStatus.OPEN.value)
        for gap in gaps:
            if gap.capability.casefold() not in {x.casefold() for x in actor.capabilities}:
                continue
            if gap.territory and gap.territory.casefold() not in {x.casefold() for x in actor.territories}:
                continue
            if actor.actor_id not in gap.resolved_actor_ids:
                gap.resolved_actor_ids.append(actor.actor_id)
            gap.status = ServiceGapStatus.RESOLVED
            gap.updated_at = datetime.now(UTC)
            if self.store:
                await self.store.save_gap(gap)

    async def _reconcile_organization_gaps(self, organization: OrganizationProfile) -> None:
        """Close open gaps when a verified organization becomes usable."""
        if organization.status not in {ActorStatus.VERIFIED, ActorStatus.ACTIVE}:
            return
        if not any(channel.currently_verified for channel in organization.channels):
            return
        gaps = await self.list_gaps(organization.tenant_id, ServiceGapStatus.OPEN.value)
        capabilities = {item.casefold() for item in organization.capabilities}
        territories = {item.casefold() for item in organization.territory_ids}
        for gap in gaps:
            if gap.capability.casefold() not in capabilities:
                continue
            if gap.territory and gap.territory.casefold() not in territories:
                continue
            if organization.organization_id not in gap.resolved_organization_ids:
                gap.resolved_organization_ids.append(organization.organization_id)
            gap.status = ServiceGapStatus.RESOLVED
            gap.updated_at = datetime.now(UTC)
            if self.store:
                await self.store.save_gap(gap)


__all__ = ["ActorProfile", "ActorStatus", "ContactChannel", "EcosystemRegistry", "OrganizationProfile", "ResponsibilityAssignment", "ServiceGap", "ServiceGapStatus", "TerritoryProfile"]
