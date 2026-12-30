import asyncio

import pytest

from core.coordination.service import CoordinationService, CoordinationStatus
from core.ecosystem.service import ActorProfile, ActorStatus, ContactChannel, EcosystemRegistry


@pytest.mark.asyncio
async def test_coordination_plan_uses_only_verified_actor_and_never_fakes_dispatch():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="claimed", tenant_id="u1", display_name="Claimed",
        capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="x", verified=True)],
    ))
    await registry.register_actor(ActorProfile(
        actor_id="verified", tenant_id="u1", display_name="Verified",
        identity_status=ActorStatus.VERIFIED, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="y", verified=True)],
    ))
    service = CoordinationService(registry)
    plan = await service.create_plan(user_id="u1", capability="inspect", territory="zone-a", message="Vérifier les faits")
    assert [item.actor_id for item in plan.participants] == ["verified"]
    assert plan.status == CoordinationStatus.PLANNED
    blocked = await service.dispatch(plan.request_id, "u1", confirmed=True)
    assert blocked is not None
    assert blocked.status == CoordinationStatus.UNAVAILABLE
    assert blocked.unavailable_reason


@pytest.mark.asyncio
async def test_response_is_scoped_to_planned_actor_and_saved():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="verified", tenant_id="u1", display_name="Verified",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="y", verified=True)],
    ))
    service = CoordinationService(registry)
    plan = await service.create_plan(user_id="u1", capability="inspect", territory="zone-a", message="Vérifier les faits")
    with pytest.raises(PermissionError):
        await service.record_response(plan.request_id, "u1", actor_id="unknown", outcome="REFUSED", message="non")
    updated = await service.record_response(plan.request_id, "u1", actor_id="verified", outcome="ACCEPTED", message="Je prends en charge")
    assert updated is not None
    assert updated.status == CoordinationStatus.RESOLVED
    assert updated.responses[0].actor_id == "verified"


@pytest.mark.asyncio
async def test_no_transport_remains_unavailable_even_after_confirmation():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="verified", tenant_id="u1", display_name="Verified",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="y", verified=True)],
    ))
    service = CoordinationService(registry)
    plan = await service.create_plan(user_id="u1", capability="inspect", territory="zone-a", message="Vérifier")
    result = await service.dispatch(plan.request_id, "u1", confirmed=True)
    assert result is not None and result.status == CoordinationStatus.UNAVAILABLE
    assert result.participants[0].status == "PLANNED"


@pytest.mark.asyncio
async def test_injected_transport_requires_verified_delivery_before_waiting_response():
    class Transport:
        def __init__(self):
            self.calls = 0

        async def send(self, participant, *, message, request_id):
            self.calls += 1
            return {"delivery_id": "delivery-1", "provider": "test-transport"}

    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="verified", tenant_id="u1", display_name="Verified",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="y", verified=True)],
    ))
    transport = Transport()
    service = CoordinationService(registry, transport=transport)
    plan = await service.create_plan(user_id="u1", capability="inspect", territory="zone-a", message="Vérifier")
    result, repeated = await asyncio.gather(
        service.dispatch(plan.request_id, "u1", confirmed=True),
        service.dispatch(plan.request_id, "u1", confirmed=True),
    )
    assert result is not None and result.status == CoordinationStatus.WAITING_RESPONSE
    assert repeated is not None and repeated.status == CoordinationStatus.WAITING_RESPONSE
    assert result.participants[0].status == "CONTACTED"
    assert result.participants[0].contact_reference == "delivery-1"
    assert transport.calls == 1


@pytest.mark.asyncio
async def test_uncertain_transport_result_is_terminal_and_never_replayed():
    class TimeoutAfterAcceptance:
        def __init__(self):
            self.calls = 0

        async def send(self, participant, *, message, request_id):
            self.calls += 1
            raise TimeoutError("provider response lost after acceptance")

    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="timeout-actor", tenant_id="tenant", display_name="Responder",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="actor", verified=True)],
    ))
    transport = TimeoutAfterAcceptance()
    service = CoordinationService(registry, transport=transport)
    plan = await service.create_plan(
        user_id="tenant", capability="inspect", territory="zone-a", message="Inspecter la zone.",
    )

    result = await service.dispatch(plan.request_id, "tenant", confirmed=True)
    assert result is not None and result.status == CoordinationStatus.OUTCOME_UNKNOWN
    assert result.participants[0].status == "OUTCOME_UNKNOWN"
    replay = await service.dispatch(plan.request_id, "tenant", confirmed=True)
    assert replay is not None and replay.status == CoordinationStatus.OUTCOME_UNKNOWN
    assert transport.calls == 1


@pytest.mark.asyncio
async def test_external_response_is_idempotent():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="verified", tenant_id="u1", display_name="Verified",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="y", verified=True)],
    ))
    service = CoordinationService(registry)
    plan = await service.create_plan(user_id="u1", capability="inspect", territory="zone-a", message="Vérifier")
    first = await service.record_response(plan.request_id, "u1", actor_id="verified", outcome="ACCEPTED", message="ok", external_event_id="evt-1")
    second = await service.record_response(plan.request_id, "u1", actor_id="verified", outcome="ACCEPTED", message="ok", external_event_id="evt-1")
    assert first is not None and second is not None
    assert len(second.responses) == 1


@pytest.mark.asyncio
async def test_coordination_plan_is_idempotent_for_open_case_need():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="idempotent-actor", tenant_id="tenant", display_name="Verified actor",
        identity_status=ActorStatus.VERIFIED, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="actor", verified=True)],
    ))
    service = CoordinationService(registry)
    first = await service.create_plan(
        user_id="tenant", case_id="case-idem", capability="inspect",
        territory="zone-a", message="Inspecter la zone.",
    )
    second = await service.create_plan(
        user_id="tenant", case_id="case-idem", capability="inspect",
        territory="zone-a", message="Inspecter la zone à nouveau.",
    )
    assert second.request_id == first.request_id
    assert len(await service.list_for_user("tenant")) == 1


@pytest.mark.asyncio
async def test_verified_response_wakes_the_orchestrator_handler():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="wake-actor", tenant_id="tenant", display_name="Responder",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="actor", verified=True)],
    ))
    received = []

    async def handler(request, response):
        received.append((request.request_id, response.response_id))

    service = CoordinationService(registry, response_handler=handler)
    plan = await service.create_plan(
        user_id="tenant", case_id="case-wake", capability="inspect",
        territory="zone-a", message="Inspecter la zone.",
    )
    await service.record_response(
        plan.request_id, "tenant", actor_id="wake-actor", outcome="ACCEPTED", message="Pris en charge",
    )
    assert received == [(plan.request_id, plan.responses[0].response_id)]


@pytest.mark.asyncio
async def test_real_delivery_creates_one_case_followup():
    class Transport:
        async def send(self, participant, *, message, request_id):
            return {"delivery_id": "delivery-followup", "provider": "test"}

    created = []

    async def create_followup(request, due_at):
        created.append((request.request_id, request.case_id, due_at))
        return type("FollowUpRef", (), {"follow_up_id": "fup-coordination-1"})()

    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="followup-actor", tenant_id="tenant", display_name="Responder",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="actor", verified=True)],
    ))
    service = CoordinationService(registry, transport=Transport(), followup_creator=create_followup)
    plan = await service.create_plan(
        user_id="tenant", case_id="case-followup", capability="inspect",
        territory="zone-a", message="Inspecter la zone.",
    )
    dispatched = await service.dispatch(plan.request_id, "tenant", confirmed=True)
    assert dispatched is not None and dispatched.follow_up_ids == ["fup-coordination-1"]
    assert len(created) == 1


@pytest.mark.asyncio
async def test_preplanned_coordination_can_be_attached_to_case_once_created():
    registry = EcosystemRegistry()
    service = CoordinationService(registry)
    plan = await service.create_plan(
        user_id="tenant", case_id=None, capability="inspect",
        territory="zone-a", message="Inspecter la zone.",
    )
    attached = await service.attach_case(plan.request_id, "tenant", "case-created-later")
    assert attached is not None and attached.case_id == "case-created-later"
    with pytest.raises(ValueError):
        await service.attach_case(plan.request_id, "tenant", "other-case")
