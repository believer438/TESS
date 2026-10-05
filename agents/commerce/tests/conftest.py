"""Isolation des fixtures commerce vis-à-vis du .env de production locale."""

import pytest


@pytest.fixture(autouse=True)
def commerce_fixture_mode(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TESS_EXTERNAL_MODE", "MOCK")
    monkeypatch.setenv("TESS_ALLOW_MOCK_CONNECTORS", "true")
    from core.config.settings import get_settings
    import core.integrations.connect as connect_module

    get_settings.cache_clear()
    connect_module._CONNECT_SERVICE = None
    yield
    connect_module._CONNECT_SERVICE = None
    get_settings.cache_clear()
