"""B-ID OIDC access-token validation at the API identity boundary."""

from __future__ import annotations

import base64
import time
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import HTTPException

from core.config.settings import IdentitySettings
from core.api.services.identity import IdentityService
from core.api.stubs.identity import IdentityStub
from core.identity.oidc import BIDTokenIntrospector
from core.identity import routes as identity_routes


def _payload(**overrides: object) -> dict[str, object]:
    return {
        "active": True,
        "iss": "https://b-id-login.onrender.com",
        "client_id": "tess-server",
        "sub": "user-123",
        "scope": "openid profile city.report:create",
        "exp": int(time.time()) + 120,
        **overrides,
    }


def _introspector(
    payload: dict[str, object],
    *,
    on_request=None,
) -> BIDTokenIntrospector:
    def handle(request: httpx.Request) -> httpx.Response:
        if on_request is not None:
            on_request(request)
        return httpx.Response(200, json=payload)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return BIDTokenIntrospector(
        issuer="https://b-id-login.onrender.com",
        introspection_url="https://b-id-login.onrender.com/oauth/introspect",
        audience="b-id",
        client_id="tess-server",
        client_secret="server-secret-test-only",
        client=client,
    )


@pytest.mark.asyncio
async def test_bid_access_token_is_introspected_and_maps_only_returned_scopes() -> None:
    captured: dict[str, object] = {}

    def inspect(request: httpx.Request) -> None:
        captured["form"] = parse_qs(request.content.decode())
        captured["authorization"] = request.headers["authorization"]

    validator = _introspector(_payload(), on_request=inspect)
    try:
        identity = IdentityService(oidc_introspector=validator)
        user = await identity.validate_token("opaque-bid-access-token")
    finally:
        await validator._client.aclose()

    expected_basic = base64.b64encode(b"tess-server:server-secret-test-only").decode()
    assert user is not None
    assert user.user_id == "user-123"
    assert user.session_id.startswith("bid_")
    assert "opaque-bid-access-token" not in user.session_id
    assert user.permissions == ["city.report:create"]
    assert captured["form"] == {
        "token": ["opaque-bid-access-token"],
        "token_type_hint": ["access_token"],
    }
    assert captured["authorization"] == f"Basic {expected_basic}"


@pytest.mark.asyncio
async def test_bid_opaque_token_uses_introspection_when_tess_database_is_available() -> None:
    validator = _introspector(_payload())
    try:
        identity = IdentityService(db_available=True, oidc_introspector=validator)
        user = await identity.validate_token("opaque-bid-access-token")
    finally:
        await validator._client.aclose()

    assert user is not None
    assert user.user_id == "user-123"
    assert user.permissions == ["city.report:create"]


@pytest.mark.asyncio
@pytest.mark.parametrize("db_available", [False, True])
async def test_bid_configuration_rejects_local_stub_tokens_even_on_provider_failure(
    db_available: bool,
) -> None:
    local_stub = IdentityStub()
    local_token = (await local_stub.login("local@example.test", "password")).access_token
    validator = _introspector(_payload(active=False))
    identity = IdentityService(db_available=db_available, oidc_introspector=validator)
    # Simulate a token issued before the deployment switched to B-ID or during
    # a previous local fallback. The same validator boundary must reject it.
    identity._stub = local_stub
    try:
        assert await identity.validate_token(local_token) is None
    finally:
        await validator._client.aclose()


@pytest.mark.asyncio
async def test_bid_configuration_disables_local_login_refresh_and_logout() -> None:
    validator = _introspector(_payload())
    identity = IdentityService(oidc_introspector=validator)
    try:
        for operation in (
            lambda: identity.login("user@example.test", "password"),
            lambda: identity.refresh("local-token"),
            lambda: identity.logout("local-token"),
        ):
            with pytest.raises(HTTPException) as error:
                await operation()
            assert error.value.status_code == 501
    finally:
        await validator._client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("profile_sub", ["user-123", "different-user"])
async def test_bid_profile_comes_from_matching_userinfo_subject(profile_sub: str) -> None:
    captured: dict[str, str] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["authorization"]
        return httpx.Response(
            200,
            json={
                "sub": profile_sub,
                "name": "Amina Test",
                "email": "amina@example.test",
                "email_verified": True,
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    validator = BIDTokenIntrospector(
        issuer="https://b-id-login.onrender.com",
        introspection_url="https://b-id-login.onrender.com/oauth/introspect",
        audience="b-id",
        client_id="tess-server",
        client_secret="server-secret-test-only",
        client=client,
    )
    try:
        profile = await IdentityService(oidc_introspector=validator).get_user(
            "user-123",
            access_token="opaque-bid-access-token",
        )
    finally:
        await client.aclose()

    assert captured["url"] == "https://b-id-login.onrender.com/oauth/userinfo"
    assert captured["authorization"] == "Bearer opaque-bid-access-token"
    if profile_sub == "user-123":
        assert profile["display_name"] == "Amina Test"
        assert profile["email"] == "amina@example.test"
        assert profile["email_verified"] is True
    else:
        assert profile["display_name"] is None
        assert profile["email"] == ""
        assert profile["email_verified"] is None


@pytest.mark.asyncio
async def test_bid_identity_scopes_never_become_application_permissions() -> None:
    validator = _introspector(_payload(scope="openid profile email"))
    try:
        user = await validator.validate("opaque-bid-access-token")
    finally:
        await validator._client.aclose()

    assert user is not None
    assert user.permissions == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "changes",
    [
        {"active": False},
        {"iss": "https://attacker.invalid"},
        {"aud": "another-api"},
        {"client_id": "another-client"},
        {"sub": ""},
        {"exp": int(time.time()) - 1},
        {"exp": "not-a-number"},
    ],
)
async def test_bid_introspection_rejects_untrusted_or_inactive_claims(
    changes: dict[str, object],
) -> None:
    validator = _introspector(_payload(**changes))
    try:
        assert await validator.validate("opaque-bid-access-token") is None
    finally:
        await validator._client.aclose()


def test_bid_oidc_configuration_stays_disabled_until_confidential_client_exists() -> None:
    settings = IdentitySettings(
        oidc_issuer="https://b-id-login.onrender.com",
        oidc_introspection_url="https://b-id-login.onrender.com/oauth/introspect",
    )

    assert BIDTokenIntrospector.from_settings(settings) is None


def test_bid_client_secret_is_not_in_settings_repr() -> None:
    settings = IdentitySettings(oidc_client_secret="confidential-test-value")

    assert "confidential-test-value" not in repr(settings)


def test_bid_oidc_configuration_rejects_partial_confidential_client() -> None:
    settings = IdentitySettings(
        oidc_issuer="https://b-id-login.onrender.com",
        oidc_introspection_url="https://b-id-login.onrender.com/oauth/introspect",
        oidc_client_id="tess-server",
    )

    with pytest.raises(ValueError, match="validation B-ID exige"):
        BIDTokenIntrospector.from_settings(settings)


def test_bid_oidc_configuration_requires_b_id_token_audience() -> None:
    with pytest.raises(ValueError, match="audience.*`b-id`"):
        BIDTokenIntrospector(
            issuer="https://b-id-login.onrender.com",
            introspection_url="https://b-id-login.onrender.com/oauth/introspect",
            audience="tess-api",
            client_id="tess-server",
            client_secret="server-secret-test-only",
        )


@pytest.mark.parametrize(
    "issuer,introspection_url",
    [
        ("http://b-id.example", "https://b-id.example/oauth/introspect"),
        ("https://user:secret@b-id.example", "https://b-id.example/oauth/introspect"),
        ("https://b-id.example", "https://user:secret@b-id.example/oauth/introspect"),
        ("https:///missing-host", "https://b-id.example/oauth/introspect"),
    ],
)
def test_bid_oidc_rejects_unsafe_or_invalid_urls(issuer: str, introspection_url: str) -> None:
    with pytest.raises(ValueError, match="URL OIDC"):
        BIDTokenIntrospector(
            issuer=issuer,
            introspection_url=introspection_url,
            audience="b-id",
            client_id="tess-server",
            client_secret="server-secret-test-only",
        )


def test_bid_configuration_disables_local_password_authentication(monkeypatch) -> None:
    settings = IdentitySettings(oidc_client_id="tess-server")
    monkeypatch.setattr(
        identity_routes,
        "get_tess_settings",
        lambda: SimpleNamespace(
            identity=settings,
            platform=SimpleNamespace(env="development"),
        ),
    )

    with pytest.raises(HTTPException) as error:
        identity_routes._ensure_local_auth_enabled()

    assert error.value.status_code == 501


@pytest.mark.asyncio
async def test_production_without_bid_fails_closed_instead_of_issuing_local_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from core.api.services import identity as identity_service_module

    settings = SimpleNamespace(
        identity=IdentitySettings(_env_file=None),
        platform=SimpleNamespace(env="production"),
    )
    monkeypatch.setattr(identity_service_module, "get_settings", lambda: settings)
    identity = IdentityService(db_available=False)

    for operation in (
        lambda: identity.login("citizen@example.test", "password"),
        lambda: identity.refresh("local-token"),
        lambda: identity.logout("local-token"),
    ):
        with pytest.raises(HTTPException) as error:
            await operation()
        assert error.value.status_code == 503
    assert await identity.validate_token("stub-token") is None
    assert (await identity.health())["status"] == "UNAVAILABLE"
