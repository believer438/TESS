"""Organisations, memberships et rôles."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.database.models.organizations import Membership, Organization, OrganizationRole

from ..mappers import as_uuid, to_membership_response, to_organization_response
from ..schemas import (
    MembershipAddRequest,
    MembershipResponse,
    OrganizationCreateRequest,
    OrganizationResponse,
)


class OrganizationService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def create_organization(self, payload: OrganizationCreateRequest) -> OrganizationResponse:
        org = Organization(
            org_type=payload.organization_type,
            name=payload.name,
            slug=payload.slug or payload.name.lower().replace(" ", "-")[:128],
            location=payload.location,
            metadata_=payload.metadata,
            is_active=True,
        )
        self._db.add(org)
        await self._db.flush()
        return to_organization_response(org)

    async def get_organization(self, organization_id: str) -> Organization | None:
        result = await self._db.execute(
            select(Organization).where(Organization.id == as_uuid(organization_id))
        )
        return result.scalar_one_or_none()

    async def add_member(
        self,
        organization_id: str,
        payload: MembershipAddRequest,
    ) -> MembershipResponse:
        role_slug = payload.roles[0] if payload.roles else "member"
        role = await self._get_or_create_role(organization_id, role_slug)

        membership = Membership(
            organization_id=as_uuid(organization_id),
            user_id=as_uuid(payload.user_id),
            organization_role_id=role.id,
            status="active",
        )
        self._db.add(membership)
        await self._db.flush()

        return to_membership_response(membership, role)

    async def list_user_memberships(self, user_id: str) -> list[MembershipResponse]:
        result = await self._db.execute(
            select(Membership)
            .where(Membership.user_id == as_uuid(user_id), Membership.status == "active")
            .options(selectinload(Membership.organization))
        )
        memberships = result.scalars().all()
        responses: list[MembershipResponse] = []
        for membership in memberships:
            role = await self._get_role(membership.organization_role_id)
            responses.append(to_membership_response(membership, role))
        return responses

    async def get_membership_roles(self, user_id: str, organization_id: str) -> list[str]:
        result = await self._db.execute(
            select(Membership).where(
                Membership.user_id == as_uuid(user_id),
                Membership.organization_id == as_uuid(organization_id),
                Membership.status == "active",
            )
        )
        membership = result.scalar_one_or_none()
        if not membership or not membership.organization_role_id:
            return []
        role = await self._get_role(membership.organization_role_id)
        return [role.slug] if role else []

    async def _get_role(self, role_id) -> OrganizationRole | None:
        if not role_id:
            return None
        result = await self._db.execute(
            select(OrganizationRole).where(OrganizationRole.id == role_id)
        )
        return result.scalar_one_or_none()

    async def _get_or_create_role(self, organization_id: str, slug: str) -> OrganizationRole:
        result = await self._db.execute(
            select(OrganizationRole).where(
                OrganizationRole.organization_id == as_uuid(organization_id),
                OrganizationRole.slug == slug,
            )
        )
        role = result.scalar_one_or_none()
        if role:
            return role

        role = OrganizationRole(
            organization_id=as_uuid(organization_id),
            slug=slug,
            name=slug.replace("_", " ").title(),
            permissions=[],
        )
        self._db.add(role)
        await self._db.flush()
        return role
