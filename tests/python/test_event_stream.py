from core.api.routes.events import event_is_visible_to_user
from core.events.bus import EventType, create_event_envelope


def test_event_stream_isolates_user_and_event_type():
    own = create_event_envelope(
        EventType.NOTIFICATION_CREATED,
        "notification-service",
        "corr-1",
        {"user_id": "user-1", "title": "Visible"},
    )
    other = own.model_copy(update={"payload": {"user_id": "user-2"}})
    internal = create_event_envelope(
        EventType.POLICY_EVALUATED,
        "policy",
        "corr-1",
        {"user_id": "user-1"},
    )

    assert event_is_visible_to_user(own, "user-1") is True
    assert event_is_visible_to_user(other, "user-1") is False
    assert event_is_visible_to_user(internal, "user-1") is False


def test_mission_event_visibility_requires_explicit_user_scope():
    own = create_event_envelope(
        EventType.MISSION_UPDATED,
        "mission-system",
        "mission-1",
        {"mission_id": "mission-1", "user_id": "user-1", "status": "RUNNING"},
    )
    missing_scope = create_event_envelope(
        EventType.MISSION_UPDATED,
        "mission-system",
        "mission-2",
        {"mission_id": "mission-2", "status": "RUNNING"},
    )
    assert event_is_visible_to_user(own, "user-1") is True
    assert event_is_visible_to_user(own, "user-2") is False
    assert event_is_visible_to_user(missing_scope, "user-1") is False


def test_case_lifecycle_events_are_visible_only_to_the_case_owner():
    event = create_event_envelope(
        EventType.CASE_STATUS_CHANGED,
        "tess-case-service",
        "case-1",
        {"user_id": "user-1", "case_id": "case-1", "status": "ASSIGNED"},
    )
    internal = event.model_copy(update={"payload": {"case_id": "case-1", "status": "ASSIGNED"}})

    assert event_is_visible_to_user(event, "user-1") is True
    assert event_is_visible_to_user(event, "user-2") is False
    assert event_is_visible_to_user(internal, "user-1") is False
