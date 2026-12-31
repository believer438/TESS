import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from core.coordination.service import CoordinationService, CoordinationStatus
from core.ecosystem.service import ActorProfile, ActorStatus, ContactChannel, EcosystemRegistry
from core.events.bus import AsyncEventBus, EventType
from core.notifications.service import NotificationService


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
    challenge = await service.request_dispatch_confirmation(plan.request_id, "u1")
    assert challenge is not None
    blocked = await service.dispatch(
        plan.request_id,
        "u1",
        confirmation_token=challenge["confirmation_token"],
    )
    assert blocked is not None
    assert blocked.status == CoordinationStatus.UNAVAILABLE
    assert blocked.unavailable_reason
    assert blocked.confirmation_token_hash is None
    assert blocked.confirmation_consumed_at is not None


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
    challenge = await service.request_dispatch_confirmation(plan.request_id, "u1")
    assert challenge is not None
    result = await service.dispatch(
        plan.request_id,
        "u1",
        confirmation_token=challenge["confirmation_token"],
    )
    assert result is not None and result.status == CoordinationStatus.UNAVAILABLE
    assert result.participants[0].status == "PLANNED"


@pytest.mark.asyncio
async def test_coordination_lifecycle_reaches_user_without_claiming_delivery(tmp_path):
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="verified", tenant_id="u1", display_name="Verified",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="sms", address="verified-private-address", verified=True)],
    ))
    bus = AsyncEventBus()
    events = []
    bus.subscribe("*", events.append)
    notifications = NotificationService(event_bus=bus, path=tmp_path / "notifications.json")
    service = CoordinationService(registry, event_bus=bus)
    plan = await service.create_plan(
        user_id="u1", capability="inspect", territory="zone-a",
        message="Détail privé du signalement", case_id="case-1",
    )

    challenge = await service.request_dispatch_confirmation(plan.request_id, "u1")
    assert challenge is not None
    result = await service.dispatch(
        plan.request_id, "u1", confirmation_token=challenge["confirmation_token"]
    )

    assert result is not None and result.status == CoordinationStatus.UNAVAILABLE
    event_types = [event.event_type for event in events]
    assert event_types.count(EventType.COORDINATION_CONFIRMATION_REQUIRED) == 1
    assert event_types.count(EventType.COORDINATION_STATUS_CHANGED) == 1
    assert event_types.count(EventType.NOTIFICATION_CREATED) == 2
    user_items = await notifications.list_for_user("u1")
    assert len(user_items) == 2
    assert any("confirmation" in item.body.lower() for item in user_items)
    assert any("Aucun envoi externe" in item.body for item in user_items)
    assert "Détail privé" not in str(user_items)
    assert "verified-private-address" not in str(user_items)
    notifications.close()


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
    challenge = await service.request_dispatch_confirmation(plan.request_id, "u1")
    assert challenge is not None
    token = challenge["confirmation_token"]
    result, repeated = await asyncio.gather(
        service.dispatch(plan.request_id, "u1", confirmation_token=token),
        service.dispatch(plan.request_id, "u1", confirmation_token=token),
    )
    assert result is not None and result.status == CoordinationStatus.WAITING_RESPONSE
    assert repeated is not None and repeated.status == CoordinationStatus.WAITING_RESPONSE
    assert result.confirmation_consumed_at is not None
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
    challenge = await service.request_dispatch_confirmation(plan.request_id, "tenant")
    assert challenge is not None
    token = challenge["confirmation_token"]

    result = await service.dispatch(plan.request_id, "tenant", confirmation_token=token)
    assert result is not None and result.status == CoordinationStatus.OUTCOME_UNKNOWN
    assert result.confirmation_consumed_at is not None
    assert result.participants[0].status == "OUTCOME_UNKNOWN"
    replay = await service.dispatch(plan.request_id, "tenant", confirmation_token=token)
    assert replay is not None and replay.status == CoordinationStatus.OUTCOME_UNKNOWN
    assert transport.calls == 1


@pytest.mark.asyncio
async def test_dispatch_confirmation_is_bound_to_exact_plan_and_not_publicly_serialized():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="bound-actor", tenant_id="tenant", display_name="Responder",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="verified-recipient", verified=True)],
    ))
    service = CoordinationService(registry)
    plan = await service.create_plan(
        user_id="tenant", capability="inspect", territory="zone-a", message="Inspecter la zone.",
    )
    challenge = await service.request_dispatch_confirmation(plan.request_id, "tenant")

    assert challenge is not None
    assert challenge["operation"]["participants"][0]["channel_addresses"] == {
        "tess": "verified-recipient",
    }
    assert datetime.now(UTC) < challenge["expires_at"] <= datetime.now(UTC) + timedelta(minutes=11)
    public_plan = plan.public_payload()
    assert "confirmation_token_hash" not in public_plan
    assert "confirmation_action_hash" not in public_plan

    with pytest.raises(PermissionError, match="Confirmation de dispatch"):
        await service.dispatch(
            plan.request_id,
            "tenant",
            confirmation_token="wrong-token-value-that-is-long-enough",
        )

    plan.message = "Inspecter une autre zone."
    with pytest.raises(PermissionError, match="Confirmation de dispatch"):
        await service.dispatch(
            plan.request_id,
            "tenant",
            confirmation_token=challenge["confirmation_token"],
        )


@pytest.mark.asyncio
async def test_expired_dispatch_confirmation_is_rejected():
    registry = EcosystemRegistry()
    await registry.register_actor(ActorProfile(
        actor_id="expired-actor", tenant_id="tenant", display_name="Responder",
        identity_status=ActorStatus.ACTIVE, capabilities=["inspect"], territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="recipient", verified=True)],
    ))
    service = CoordinationService(registry)
    plan = await service.create_plan(
        user_id="tenant", capability="inspect", territory="zone-a", message="Inspecter la zone.",
    )
    challenge = await service.request_dispatch_confirmation(plan.request_id, "tenant")
    assert challenge is not None
    plan.confirmation_expires_at = datetime.now(UTC) - timedelta(seconds=1)

    with pytest.raises(PermissionError, match="Confirmation de dispatch"):
        await service.dispatch(
            plan.request_id,
            "tenant",
            confirmation_token=challenge["confirmation_token"],
        )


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
async def test_coordination_plan_reuses_unknown_dispatch_for_same_case_need():
    registry = EcosystemRegistry()
    service = CoordinationService(registry)
    first = await service.create_plan(
        user_id="tenant", case_id="case-unknown", capability="inspect",
        territory="zone-a", message="Inspecter la zone.",
    )
    first.status = CoordinationStatus.OUTCOME_UNKNOWN
    second = await service.create_plan(
        user_id="tenant", case_id="case-unknown", capability="inspect",
        territory="zone-a", message="Inspecter la zone de nouveau.",
    )

    assert second.request_id == first.request_id
    assert len(await service.list_for_user("tenant")) == 1


@pytest.mark.asyncio
async def test_concurrent_case_need_plan_creation_returns_one_deterministic_plan():
    registry = EcosystemRegistry()
    service = CoordinationService(registry)

    first, second = await asyncio.gather(
        service.create_plan(
            user_id="tenant", case_id="case-concurrent", capability="inspect",
            territory="zone-a", message="Inspecter la zone.",
        ),
        service.create_plan(
            user_id="tenant", case_id="case-concurrent", capability="inspect",
            territory="zone-a", message="Inspecter la zone.",
        ),
    )

    assert first.request_id == second.request_id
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
    challenge = await service.request_dispatch_confirmation(plan.request_id, "tenant")
    assert challenge is not None
    dispatched = await service.dispatch(
        plan.request_id,
        "tenant",
        confirmation_token=challenge["confirmation_token"],
    )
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
