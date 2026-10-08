from core.intelligence.prompt_budget import bound_messages, estimate_prompt_tokens, fit_messages_to_token_budget
from core.intelligence.types import LLMMessage, LLMRole


def test_prompt_budget_preserves_current_message_and_bounds_input() -> None:
    messages = [
        LLMMessage(role=LLMRole.SYSTEM, content="contrat de sécurité " * 1000),
        LLMMessage(role=LLMRole.USER, content="message courant à conserver"),
    ]
    bounded = bound_messages(messages, max_chars=6400)
    assert sum(len(item.content) for item in bounded) <= 6400
    assert bounded[-1].content == "message courant à conserver"
    assert estimate_prompt_tokens(bounded) > 0


def test_prompt_budget_does_not_touch_small_prompt() -> None:
    messages = [LLMMessage(role=LLMRole.USER, content="salut")]
    assert bound_messages(messages, max_chars=1000) == messages


def test_prompt_budget_really_fits_provider_envelope() -> None:
    messages = [
        LLMMessage(role=LLMRole.SYSTEM, content="instructions essentielles " * 500),
        LLMMessage(role=LLMRole.USER, content="message courant important " * 80),
    ]
    fitted = fit_messages_to_token_budget(messages, max_prompt_tokens=272)
    assert estimate_prompt_tokens(fitted) <= 272
    assert "message courant important" in fitted[-1].content
