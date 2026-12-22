from types import SimpleNamespace

from core.intelligence.config import AIProviderName
from core.config.settings import IdentitySettings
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


def test_ready_check_reports_bid_disabled_without_confidential_client():
    status, detail = tess_ready_check.check_bid_configuration(
        IdentitySettings(
            oidc_issuer="https://b-id-login.onrender.com",
            oidc_introspection_url="https://b-id-login.onrender.com/oauth/introspect",
        )
    )

    assert status == "DISABLED"
    assert "client confidentiel absent" in detail


def test_ready_check_reports_partial_bid_configuration_without_secret_leak():
    settings = IdentitySettings(
        oidc_issuer="https://b-id-login.onrender.com",
        oidc_introspection_url="https://b-id-login.onrender.com/oauth/introspect",
        oidc_client_id="tess-private-client",
        oidc_client_secret="never-print-this",
    )

    status, detail = tess_ready_check.check_bid_configuration(settings)

    assert status == "INVALID"
    assert "never-print-this" not in detail


def test_ready_check_labels_bid_configured_client_as_not_probed():
    status, detail = tess_ready_check.check_bid_configuration(
        IdentitySettings(
            oidc_issuer="https://b-id-login.onrender.com",
            oidc_introspection_url="https://b-id-login.onrender.com/oauth/introspect",
            oidc_audience="tess-api",
            oidc_client_id="tess-private-client",
            oidc_client_secret="server-secret-test-only",
        )
    )

    assert status == "CONFIGURED_NOT_PROBED"
    assert "token de test" in detail
    assert "server-secret-test-only" not in detail
