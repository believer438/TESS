"""Fixtures partagées — tests d'intégration TESS."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from core.api.config import Settings, get_settings as get_api_settings


@pytest.fixture
def integration_settings() -> Settings:
    return Settings(
        auth_dev_bypass=False,
        auth_required=True,
        rate_limit_enabled=False,
    )


@pytest.fixture
def client(integration_settings: Settings) -> TestClient:
    get_api_settings.cache_clear()
    from core.api.app import create_app

    app = create_app(integration_settings)
    with TestClient(app) as test_client:
        yield test_client
    get_api_settings.cache_clear()


@pytest.fixture
def auth_headers(client: TestClient) -> dict[str, str]:
    """Token via IdentityService (stub si PostgreSQL indisponible)."""
    identity = client.app.state.tess.identity
    token_resp = asyncio.run(identity.login("test@tess.local", "test-pass"))
    return {
        "Authorization": f"Bearer {token_resp.access_token}",
        "X-Session-Id": token_resp.session_id,
    }


@pytest.fixture
def bypass_client() -> TestClient:
    """Client avec auth dev bypass pour tests login HTTP identity."""
    get_api_settings.cache_clear()
    settings = Settings(auth_dev_bypass=True, auth_required=True, rate_limit_enabled=False)
    from core.api.app import create_app

    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client
    get_api_settings.cache_clear()
