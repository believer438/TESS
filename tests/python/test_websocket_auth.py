from __future__ import annotations

from types import SimpleNamespace

import pytest

from core.api.schemas import UserContext
from core.api.websocket.chat import _resolve_ws_user
from core.security.defaults import phase0_stub_permissions


class _Identity:
    async def validate_token(self, _token: str):
        return None


def _websocket(*, authorization: str = ""):
    return SimpleNamespace(
        headers={"Authorization": authorization},
        app=SimpleNamespace(
            state=SimpleNamespace(
                tess=SimpleNamespace(identity=_Identity()),
            ),
        ),
    )


@pytest.mark.asyncio
async def test_websocket_optional_auth_creates_permissionless_guest(monkeypatch):
    monkeypatch.setattr(
        "core.api.websocket.chat.get_settings",
        lambda: SimpleNamespace(auth_dev_bypass=False, auth_required=False),
    )

    user = await _resolve_ws_user(
        _websocket(), session_id="guest-session-1", user_id="untrusted-header-user"
    )

    assert user is not None
    assert user.user_id == "guest_guest-session-1"
    assert user.session_id == "guest-session-1"
    assert user.roles == ["guest"]
    assert user.permissions == []


@pytest.mark.asyncio
async def test_websocket_phase0_permissions_require_explicit_dev_bypass(monkeypatch):
    monkeypatch.setattr(
        "core.api.websocket.chat.get_settings",
        lambda: SimpleNamespace(auth_dev_bypass=True, auth_required=True),
    )

    user = await _resolve_ws_user(
        _websocket(), session_id="dev-session", user_id="developer"
    )

    assert user is not None
    assert user.user_id == "developer"
    assert user.permissions == phase0_stub_permissions()


@pytest.mark.asyncio
async def test_websocket_required_auth_rejects_missing_or_invalid_token(monkeypatch):
    monkeypatch.setattr(
        "core.api.websocket.chat.get_settings",
        lambda: SimpleNamespace(auth_dev_bypass=False, auth_required=True),
    )

    user = await _resolve_ws_user(
        _websocket(authorization="Bearer invalid-token"),
        session_id="session-1",
        user_id="untrusted-header-user",
    )

    assert user is None


@pytest.mark.asyncio
async def test_websocket_optional_auth_with_invalid_token_remains_guest(monkeypatch):
    monkeypatch.setattr(
        "core.api.websocket.chat.get_settings",
        lambda: SimpleNamespace(auth_dev_bypass=False, auth_required=False),
    )

    user = await _resolve_ws_user(
        _websocket(authorization="Bearer invalid-token"),
        session_id="guest-session-2",
        user_id="untrusted-header-user",
    )

    assert user is not None
    assert user.roles == ["guest"]
    assert user.permissions == []


@pytest.mark.asyncio
async def test_websocket_uses_identity_permissions_for_valid_token(monkeypatch):
    expected = UserContext(
        user_id="bid-subject",
        session_id="bid-session",
        permissions=["city.report:read_own"],
    )

    class ValidIdentity:
        async def validate_token(self, token: str):
            assert token == "valid-token"
            return expected

    websocket = _websocket(authorization="Bearer valid-token")
    websocket.app.state.tess.identity = ValidIdentity()
    monkeypatch.setattr(
        "core.api.websocket.chat.get_settings",
        lambda: SimpleNamespace(auth_dev_bypass=False, auth_required=True),
    )

    user = await _resolve_ws_user(
        websocket, session_id="client-session", user_id="untrusted-header-user"
    )

    assert user is not None
    assert user.user_id == "bid-subject"
    assert user.session_id == "client-session"
    assert user.permissions == ["city.report:read_own"]
