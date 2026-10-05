"""API du registre d'écosystème et des manques de capacité."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.ecosystem.service import ActorProfile, ActorStatus, EcosystemRegistry, OrganizationProfile, ServiceGap, TerritoryProfile

router = APIRouter()


def _registry(request: Request) -> EcosystemRegistry:
    registry = getattr(request.app.state.tess, "ecosystem", None)
    if registry is None:
        raise HTTPException(status_code=503, detail="Ecosystem Registry indisponible")
    return registry


class CapabilitySearch(BaseModel):
    capability: str | None = Field(default=None, max_length=256)
    territory: str | None = Field(default=None, max_length=256)
    responsibility: str | None = Field(default=None, max_length=256)


class ServiceGapRequest(BaseModel):
    case_id: str | None = None
    capability: str = Field(min_length=1, max_length=256)
    territory: str | None = Field(default=None, max_length=256)
    priority: str = Field(default="P2", max_length=8)
    context: dict = Field(default_factory=dict)


class ActorReviewRequest(BaseModel):
    status: ActorStatus
    evidence: dict = Field(default_factory=dict)


@router.get("/actors", response_model=list[ActorProfile])
async def list_actors(request: Request, user: UserDep) -> list[ActorProfile]:
    return await _registry(request).list_actors(user.user_id)


@router.post("/actors", response_model=ActorProfile)
async def register_actor(body: ActorProfile, request: Request, user: UserDep) -> ActorProfile:
    # Le tenant appartient à l'identité backend, pas au frontend.
    # Une déclaration publique ne peut jamais s'auto-élever en VERIFIED/ACTIVE.
    actor = body.model_copy(update={
        "tenant_id": user.user_id,
        "account_id": user.user_id,
        "identity_status": "CLAIMED",
    })
    return await _registry(request).register_actor(actor)


@router.post("/actors/{actor_id}/review", response_model=ActorProfile)
async def review_actor(actor_id: str, body: ActorReviewRequest, request: Request, user: UserDep) -> ActorProfile:
    if "ecosystem:verify" not in user.permissions and "admin" not in user.roles:
        raise HTTPException(status_code=403, detail="Permission ecosystem:verify requise")
    actor = await _registry(request).review_actor(
        actor_id,
        tenant_id=user.user_id,
        status=body.status,
        reviewer_id=user.user_id,
        evidence=body.evidence,
        include_public=True,
    )
    if actor is None:
        raise HTTPException(status_code=404, detail="Acteur introuvable")
    return actor


@router.post("/actors/search", response_model=list[ActorProfile])
async def search_actors(body: CapabilitySearch, request: Request, user: UserDep) -> list[ActorProfile]:
    return await _registry(request).find_capable_actors(
        tenant_id=user.user_id,
        capability=body.capability,
        territory=body.territory,
        responsibility=body.responsibility,
    )


@router.get("/organizations", response_model=list[OrganizationProfile])
async def list_organizations(request: Request, user: UserDep) -> list[OrganizationProfile]:
    return await _registry(request).list_organizations(user.user_id)


@router.post("/organizations", response_model=OrganizationProfile)
async def register_organization(body: OrganizationProfile, request: Request, user: UserDep) -> OrganizationProfile:
    organization = body.model_copy(update={"tenant_id": user.user_id, "status": ActorStatus.CLAIMED})
    return await _registry(request).register_organization(organization)


@router.post("/organizations/search", response_model=list[OrganizationProfile])
async def search_organizations(body: CapabilitySearch, request: Request, user: UserDep) -> list[OrganizationProfile]:
    return await _registry(request).find_capable_organizations(
        tenant_id=user.user_id,
        capability=body.capability,
        territory=body.territory,
    )


@router.post("/organizations/{organization_id}/review", response_model=OrganizationProfile)
async def review_organization(organization_id: str, body: ActorReviewRequest, request: Request, user: UserDep) -> OrganizationProfile:
    if "ecosystem:verify" not in user.permissions and "admin" not in user.roles:
        raise HTTPException(status_code=403, detail="Permission ecosystem:verify requise")
    organization = await _registry(request).review_organization(
        organization_id, tenant_id=user.user_id, status=body.status, reviewer_id=user.user_id,
        evidence=body.evidence, include_public=True,
    )
    if organization is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    return organization


@router.get("/territories", response_model=list[TerritoryProfile])
async def list_territories(request: Request, user: UserDep) -> list[TerritoryProfile]:
    return await _registry(request).list_territories(user.user_id)


@router.post("/territories", response_model=TerritoryProfile)
async def register_territory(body: TerritoryProfile, request: Request, user: UserDep) -> TerritoryProfile:
    territory = body.model_copy(update={"tenant_id": user.user_id, "status": ActorStatus.CLAIMED})
    return await _registry(request).register_territory(territory)


@router.post("/territories/{territory_id}/review", response_model=TerritoryProfile)
async def review_territory(territory_id: str, body: ActorReviewRequest, request: Request, user: UserDep) -> TerritoryProfile:
    if "ecosystem:verify" not in user.permissions and "admin" not in user.roles:
        raise HTTPException(status_code=403, detail="Permission ecosystem:verify requise")
    territory = await _registry(request).review_territory(
        territory_id, tenant_id=user.user_id, status=body.status, reviewer_id=user.user_id,
        evidence=body.evidence, include_public=True,
    )
    if territory is None:
        raise HTTPException(status_code=404, detail="Territoire introuvable")
    return territory


@router.get("/gaps", response_model=list[ServiceGap])
async def list_gaps(request: Request, user: UserDep, status: str | None = Query(default=None)) -> list[ServiceGap]:
    return await _registry(request).list_gaps(user.user_id, status)


@router.get("/coverage")
async def coverage(request: Request, user: UserDep) -> dict:
    """Vue Operations/Admin des capacités vérifiées et des zones manquantes."""
    registry = _registry(request)
    snapshot = await registry.snapshot(user.user_id)
    gaps = await registry.list_gaps(user.user_id)
    return {
        **snapshot,
        "gaps": [gap.model_dump(mode="json") for gap in gaps],
        "resolved_gap_count": sum(gap.status.value == "RESOLVED" for gap in gaps),
    }


@router.post("/gaps", response_model=ServiceGap)
async def create_gap(body: ServiceGapRequest, request: Request, user: UserDep) -> ServiceGap:
    return await _registry(request).ensure_service_gap(
        tenant_id=user.user_id,
        case_id=body.case_id,
        capability=body.capability,
        territory=body.territory,
        priority=body.priority,
        context=body.context,
    )
