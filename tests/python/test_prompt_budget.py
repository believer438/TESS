import json

import pytest

from core.intelligence.prompt_budget import (
    PromptBudgetExceeded, bound_messages, estimate_prompt_tokens, fit_messages_to_token_budget,
)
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


@pytest.mark.parametrize("unit", ["characters", "tokens"])
def test_structured_budget_keeps_contract_and_current_message(unit: str) -> None:
    system = LLMMessage(role=LLMRole.SYSTEM, content="Contrat complet. " * 12)
    payload = {
        "message": "Quelle est la prochaine étape ?",
        "history": [{"role": "user", "content": "ancien " * 200} for _ in range(4)],
        "context": {"sources": [{"content": "document " * 300}]},
    }
    messages = [system, LLMMessage(role=LLMRole.USER, content=json.dumps(payload))]
    if unit == "characters":
        fitted = bound_messages(messages, max_chars=700)
        assert sum(len(item.content) for item in fitted) <= 700
    else:
        fitted = fit_messages_to_token_budget(messages, max_prompt_tokens=180)
        assert estimate_prompt_tokens(fitted) <= 180
    reduced = json.loads(fitted[-1].content)
    assert fitted[0] == system
    assert reduced["message"] == payload["message"]
    assert reduced["_context_omitted"] is True
    assert len(payload["history"]) == 4


def test_irreducible_structured_request_is_explicit() -> None:
    messages = [
        LLMMessage(role=LLMRole.SYSTEM, content="contrat " * 100),
        LLMMessage(role=LLMRole.USER, content=json.dumps({"message": "bonjour"})),
    ]
    with pytest.raises(PromptBudgetExceeded):
        fit_messages_to_token_budget(messages, max_prompt_tokens=50)


def test_reduction_keeps_source_reference_when_excerpt_can_be_shortened() -> None:
    messages = [
        LLMMessage(role=LLMRole.SYSTEM, content="Contrat"),
        LLMMessage(role=LLMRole.USER, content=json.dumps({
            "message": "Que dit le rapport ?",
            "sources": [{"citation": "Rapport A", "content": "détail " * 500}],
        })),
    ]
    fitted = fit_messages_to_token_budget(messages, max_prompt_tokens=130)
    payload = json.loads(fitted[-1].content)
    assert payload["sources"][0]["citation"] == "Rapport A"
    assert payload["sources"][0]["content"].endswith("…")
