from core.api.services.response_composer import compose_reply


def test_response_composer_is_natural_but_keeps_confirmation_boundary() -> None:
    reply = compose_reply(
        domain="emergency",
        risk="CRITICAL",
        mission_id="msn_1",
        status="WAITING_APPROVAL",
        allowed=True,
        reason="",
        requires_confirmation=True,
        agents=["emergency-agent"],
        tasks_executed=0,
    )

    assert "confirmation explicite" in reply
    assert "emergency-agent" in reply
    assert "appel effectué" not in reply.lower()


def test_response_composer_reports_denial_without_technical_dump() -> None:
    reply = compose_reply(
        domain="banking",
        risk="HIGH",
        mission_id=None,
        status="DENIED",
        allowed=False,
        reason="Permission insuffisante",
        requires_confirmation=False,
        agents=[],
        tasks_executed=0,
    )

    assert reply.startswith("Je préfère m'arrêter ici")
    assert "Permission insuffisante" in reply
