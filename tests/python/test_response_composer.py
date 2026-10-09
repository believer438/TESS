from core.api.services.response_composer import LLM_UNAVAILABLE_MESSAGE, compact_user_reply, compose_offline_conversation_reply, compose_reply


def test_offline_greeting_is_short_and_friendly() -> None:
    reply = compose_offline_conversation_reply("salut")
    assert reply == "Bonjour ! Je suis TESS. Comment puis-je vous aider ?"


def test_offline_unknown_conversation_stays_short() -> None:
    reply = compose_offline_conversation_reply("a bon pourquoi")
    assert reply == "Je vous écoute. Que souhaitez-vous faire ?"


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

    assert reply == LLM_UNAVAILABLE_MESSAGE
    assert "emergency-agent" not in reply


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

    assert reply == LLM_UNAVAILABLE_MESSAGE
    assert "Permission insuffisante" not in reply


def test_response_composer_keeps_general_chat_outside_missions() -> None:
    reply = compose_reply(
        domain="general",
        risk="LOW",
        mission_id=None,
        status="CONVERSATIONAL",
        allowed=True,
        reason="",
        requires_confirmation=False,
        agents=[],
        tasks_executed=0,
    )

    assert reply == LLM_UNAVAILABLE_MESSAGE


def test_response_composer_reports_local_places() -> None:
    reply = compose_reply(
        domain="local_knowledge",
        risk="LOW",
        mission_id="m-local",
        status="COMPLETED",
        allowed=True,
        reason="ok",
        requires_confirmation=False,
        agents=["local-knowledge-agent"],
        tasks_executed=1,
        local_places=[{"name": "Katindo", "latitude": -1.672, "longitude": 29.228}],
    )

    assert reply == LLM_UNAVAILABLE_MESSAGE
    assert "Katindo" not in reply


def test_response_composer_explains_failed_mission_cause() -> None:
    reply = compose_reply(
        domain="general",
        risk="LOW",
        mission_id="m-failed",
        status="FAILED",
        allowed=True,
        reason="",
        requires_confirmation=False,
        agents=["supervisor-agent"],
        tasks_executed=1,
        errors=["Agent indisponible: supervisor-agent"],
    )

    assert reply == LLM_UNAVAILABLE_MESSAGE
    assert "supervisor-agent" not in reply


def test_response_composer_distinguishes_unavailable_connector() -> None:
    reply = compose_reply(
        domain="communication",
        risk="HIGH",
        mission_id="m-unavailable",
        status="UNAVAILABLE",
        allowed=True,
        reason="",
        requires_confirmation=False,
        agents=["call-agent"],
        tasks_executed=1,
        errors=["Agent non implémenté (stub)"],
    )

    assert reply == LLM_UNAVAILABLE_MESSAGE
    assert "Aucun connecteur réel" not in reply
    assert "mobilisé" not in reply


def test_compact_user_reply_keeps_short_answers_unchanged_and_bounds_long_ones() -> None:
    assert compact_user_reply("Bonjour !") == "Bonjour !"
    result = compact_user_reply("Un mot " * 100)
    assert len(result) <= 260
    assert result.endswith("…")
