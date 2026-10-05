import pytest

from core.ecosystem.service import (
    ActorProfile,
    ActorStatus,
    ContactChannel,
    EcosystemRegistry,
    OrganizationProfile,
    ResponsibilityAssignment,
    ServiceGapStatus,
    TerritoryProfile,
)


@pytest.mark.asyncio
async def test_only_verified_active_actor_with_verified_channel_is_eligible():
    registry = EcosystemRegistry()
    await registry.register_actor(
        ActorProfile(
            actor_id="claimed",
            tenant_id="tenant",
            display_name="Claimed role",
            identity_status=ActorStatus.CLAIMED,
            capabilities=["sanitation"],
            territories=["zone-a"],
            channels=[ContactChannel(channel="tess", address="claimed", verified=True)],
        )
    )
    await registry.register_actor(
        ActorProfile(
            actor_id="unverified-channel",
            tenant_id="tenant",
            display_name="Unverified channel",
            identity_status=ActorStatus.ACTIVE,
            capabilities=["sanitation"],
            territories=["zone-a"],
            channels=[ContactChannel(channel="phone", address="+1", verified=False)],
        )
    )
    assert await registry.find_capable_actors(
        tenant_id="tenant", capability="sanitation", territory="zone-a"
    ) == []


@pytest.mark.asyncio
async def test_service_gap_is_resolved_only_by_matching_verified_actor():
    registry = EcosystemRegistry()
    gap = await registry.ensure_service_gap(
        tenant_id="tenant",
        case_id="case-1",
        capability="sanitation",
        territory="zone-a",
    )
    await registry.register_actor(
        ActorProfile(
            actor_id="wrong-zone",
            tenant_id="tenant",
            display_name="Wrong zone",
            identity_status=ActorStatus.VERIFIED,
            capabilities=["sanitation"],
            territories=["zone-b"],
            channels=[ContactChannel(channel="tess", address="wrong", verified=True)],
        )
    )
    assert (await registry.list_gaps("tenant"))[0].status == ServiceGapStatus.OPEN
    await registry.register_actor(
        ActorProfile(
            actor_id="right-actor",
            tenant_id="tenant",
            display_name="Right actor",
            identity_status=ActorStatus.ACTIVE,
            capabilities=["sanitation"],
            territories=["zone-a"],
            channels=[ContactChannel(channel="tess", address="right", verified=True)],
        )
    )
    resolved = (await registry.list_gaps("tenant"))[0]
    assert resolved.status == ServiceGapStatus.RESOLVED
    assert resolved.resolved_actor_ids == ["right-actor"]
    assert gap.gap_id == resolved.gap_id


@pytest.mark.asyncio
async def test_service_gap_is_resolved_when_verified_organization_arrives():
    registry = EcosystemRegistry()
    gap = await registry.ensure_service_gap(
        tenant_id="tenant", case_id="case-org", capability="sanitation", territory="zone-a",
    )
    await registry.register_organization(OrganizationProfile(
        organization_id="org-sanitation", tenant_id="tenant", name="Sanitation service",
        status=ActorStatus.VERIFIED, capabilities=["sanitation"], territory_ids=["zone-a"],
        channels=[ContactChannel(channel="tess", address="org", verified=True)],
    ))
    resolved = (await registry.list_gaps("tenant"))[0]
    assert gap.gap_id == resolved.gap_id
    assert resolved.status == ServiceGapStatus.RESOLVED
    assert resolved.resolved_organization_ids == ["org-sanitation"]


@pytest.mark.asyncio
async def test_legacy_responsibility_text_never_authorizes_coordination():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="claimed-role-text",
        tenant_id="tenant",
        display_name="Unverified responsibility",
        identity_status=ActorStatus.ACTIVE,
        responsibilities=["sanitation_lead"],
        channels=[ContactChannel(channel="tess", address="actor", verified=True)],
    ))
    assert await registry.find_capable_actors(
        tenant_id="tenant", responsibility="sanitation_lead"
    ) == []


@pytest.mark.asyncio
async def test_review_promotes_claimed_actor_and_keeps_evidence():
    registry = EcosystemRegistry()
    await registry.register_actor(
        ActorProfile(actor_id="claim", tenant_id="tenant", display_name="Claim", channels=[ContactChannel(channel="tess", address="x", verified=True)])
    )
    reviewed = await registry.review_actor(
        "claim", tenant_id="tenant", status=ActorStatus.VERIFIED,
        reviewer_id="reviewer", evidence={"source": "institution"},
    )
    assert reviewed is not None
    assert reviewed.coordination_eligible
    assert reviewed.metadata["last_review"]["reviewer_id"] == "reviewer"


@pytest.mark.asyncio
async def test_public_verified_actor_is_discoverable_but_not_reviewable_by_tenant():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="public-actor", tenant_id="public", display_name="Public service",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="public", verified=True)],
    ))
    found = await registry.find_capable_actors(tenant_id="citizen", capability="inspect", territory="zone-a")
    assert [actor.actor_id for actor in found] == ["public-actor"]
    assert await registry.review_actor(
        "public-actor", tenant_id="citizen", status=ActorStatus.REVOKED, reviewer_id="citizen"
    ) is None


@pytest.mark.asyncio
async def test_organization_territory_and_verified_responsibility_are_structured():
    registry = EcosystemRegistry()
    organization = await registry.register_organization(OrganizationProfile(
        organization_id="org-1", tenant_id="public", name="Service communal", status=ActorStatus.VERIFIED,
    ))
    territory = await registry.register_territory(TerritoryProfile(
        territory_id="territory-1", tenant_id="public", name="Zone A", status=ActorStatus.VERIFIED,
    ))
    await registry.register_actor(ActorProfile(
        actor_id="responsible", tenant_id="public", display_name="Responsable",
        identity_status=ActorStatus.ACTIVE, organization_ids=[organization.organization_id],
        responsibility_assignments=[ResponsibilityAssignment(
            responsibility="sanitation_lead", organization_id=organization.organization_id,
            territory_id=territory.territory_id, status=ActorStatus.ACTIVE,
        )], capabilities=["inspect"], territories=[territory.territory_id],
        channels=[ContactChannel(channel="tess", address="verified", verified=True)],
    ))
    found = await registry.find_capable_actors(tenant_id="citizen", capability="inspect", responsibility="sanitation_lead")
    assert [actor.actor_id for actor in found] == ["responsible"]
    assert (await registry.list_organizations("citizen"))[0].organization_id == organization.organization_id
    assert (await registry.list_territories("citizen"))[0].territory_id == territory.territory_id


@pytest.mark.asyncio
async def test_only_verified_organization_with_verified_channel_is_discoverable():
    registry = EcosystemRegistry()
    await registry.register_organization(OrganizationProfile(
        organization_id="org-claimed",
        tenant_id="public",
        name="Claimed service",
        status=ActorStatus.CLAIMED,
        capabilities=["sanitation"],
        territory_ids=["zone-a"],
        channels=[ContactChannel(channel="phone", address="+1", verified=True)],
    ))
    await registry.register_organization(OrganizationProfile(
        organization_id="org-no-channel",
        tenant_id="public",
        name="Unavailable service",
        status=ActorStatus.ACTIVE,
        capabilities=["sanitation"],
        territory_ids=["zone-a"],
        channels=[ContactChannel(channel="phone", address="+2", verified=False)],
    ))
    await registry.register_organization(OrganizationProfile(
        organization_id="org-valid",
        tenant_id="public",
        name="Verified service",
        status=ActorStatus.VERIFIED,
        capabilities=["sanitation"],
        territory_ids=["zone-a"],
        channels=[ContactChannel(channel="tess", address="org-valid", verified=True)],
    ))
    found = await registry.find_capable_organizations(
        tenant_id="citizen", capability="sanitation", territory="zone-a"
    )
    assert [item.organization_id for item in found] == ["org-valid"]


@pytest.mark.asyncio
async def test_snapshot_includes_verified_organization_coverage():
    registry = EcosystemRegistry()
    await registry.register_organization(OrganizationProfile(
        organization_id="org-snapshot", tenant_id="public", name="Coverage org",
        status=ActorStatus.ACTIVE, capabilities=["waste_collection"], territory_ids=["zone-b"],
        channels=[ContactChannel(channel="tess", address="org-snapshot", verified=True)],
    ))
    snapshot = await registry.snapshot("citizen")
    assert "waste_collection" in snapshot["verified_capabilities"]
    assert "zone-b" in snapshot["verified_territories"]
    assert snapshot["verified_organization_count"] == 1


@pytest.mark.asyncio
async def test_admin_review_records_evidence_for_public_organization_and_territory():
    registry = EcosystemRegistry()
    await registry.register_organization(OrganizationProfile(organization_id="org-review", tenant_id="public", name="Org"))
    await registry.register_territory(TerritoryProfile(territory_id="territory-review", tenant_id="public", name="Zone"))
    org = await registry.review_organization("org-review", tenant_id="admin", include_public=True, status=ActorStatus.VERIFIED, reviewer_id="admin", evidence={"document": "ref-1"})
    territory = await registry.review_territory("territory-review", tenant_id="admin", include_public=True, status=ActorStatus.VERIFIED, reviewer_id="admin", evidence={"source": "official"})
    assert org is not None and org.status == ActorStatus.VERIFIED
    assert territory is not None and territory.status == ActorStatus.VERIFIED
    assert org.metadata["last_review"]["evidence"]["document"] == "ref-1"
