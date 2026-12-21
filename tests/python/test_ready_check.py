from types import SimpleNamespace

from core.intelligence.config import AIProviderName
from tools import tess_ready_check


def test_ready_check_distinguishes_missing_model_credentials(monkeypatch):
    settings = SimpleNamespace(
        effective_provider=lambda: AIProviderName.OPENROUTER,
        has_llm_credentials=lambda: False,
    )
    monkeypatch.setattr(
        "core.intelligence.config.get_ai_settings",
        lambda: settings,
    )

    status, detail = tess_ready_check.check_llm_configuration()

    assert status == "UNAVAILABLE"
    assert "openrouter" in detail
    assert "absents" in detail
    assert "key" not in detail.casefold()


def test_ready_check_never_calls_a_configured_provider(monkeypatch):
    settings = SimpleNamespace(
        effective_provider=lambda: AIProviderName.OPENAI,
        has_llm_credentials=lambda: True,
    )
    monkeypatch.setattr(
        "core.intelligence.config.get_ai_settings",
        lambda: settings,
    )

    status, detail = tess_ready_check.check_llm_configuration()

    assert status == "CONFIGURED_NOT_PROBED"
    assert "--call" in detail


def test_ready_check_labels_heuristic_as_degraded(monkeypatch):
    settings = SimpleNamespace(
        effective_provider=lambda: AIProviderName.HEURISTIC,
        has_llm_credentials=lambda: False,
    )
    monkeypatch.setattr(
        "core.intelligence.config.get_ai_settings",
        lambda: settings,
    )

    status, detail = tess_ready_check.check_llm_configuration()

    assert status == "DEGRADED"
    assert "aucun modèle" in detail
