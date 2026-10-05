"""Opt-in explicite aux fixtures de connecteurs pour les tests Python."""

import pytest


@pytest.fixture(autouse=True)
def mock_connectors_only_for_python_fixture_tests(monkeypatch: pytest.MonkeyPatch):
    """Les tests de connecteurs peuvent utiliser des fixtures, le runtime non."""
    monkeypatch.setenv("TESS_ALLOW_MOCK_CONNECTORS", "true")
    monkeypatch.setenv("TESS_EXTERNAL_MODE", "MOCK")
    from connectors import registry as connector_registry
    import core.integrations.connect as connect_module
    from core.config.settings import get_settings

    get_settings.cache_clear()
    connector_registry._REGISTRY = None
    connect_module._CONNECT_SERVICE = None
    yield
    connector_registry._REGISTRY = None
    connect_module._CONNECT_SERVICE = None
    get_settings.cache_clear()
