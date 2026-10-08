import pytest

from core.intelligence.request_budget import LLMBudgetExceeded, LLMRequestBudget
from core.intelligence.types import LLMMessage, LLMRole, LLMResponse, LLMUsage


def test_request_budget_blocks_excess_model_calls() -> None:
    budget = LLMRequestBudget("req_test", max_model_calls=1)
    messages = [LLMMessage(role=LLMRole.USER, content="salut")]
    budget.reserve(messages, 16)
    with pytest.raises(LLMBudgetExceeded):
        budget.reserve(messages, 16)
    assert budget.snapshot()["blocked_calls"] == 1


def test_request_budget_records_safe_usage_only() -> None:
    budget = LLMRequestBudget("req_test")
    budget.record(
        LLMResponse(
            content="ok",
            model="test-cloud-model",
            provider="openrouter",
            usage=LLMUsage(prompt_tokens=12, completion_tokens=4, total_tokens=16),
        )
    )
    snapshot = budget.snapshot()
    assert snapshot["providers"] == ["openrouter"]
    assert snapshot["models"] == ["test-cloud-model"]
    assert snapshot["completion_tokens"] == 4


def test_request_budget_enforces_provider_prompt_plus_output_ceiling() -> None:
    budget = LLMRequestBudget("req_provider", max_provider_tokens=400)
    messages = [LLMMessage(role=LLMRole.USER, content="x" * 1200)]
    with pytest.raises(LLMBudgetExceeded, match="provider_token_budget"):
        budget.reserve(messages, 128)


def test_failed_provider_releases_prompt_reservation_for_fallback() -> None:
    budget = LLMRequestBudget("req_release", max_provider_tokens=400)
    messages = [LLMMessage(role=LLMRole.USER, content="bonjour")]
    budget.reserve(messages, 128)
    budget.release_failed_provider(messages)
    budget.reserve(messages, 128)
    assert budget.snapshot()["provider_failures"] == 1
