from core.api.services.policy import PolicyService
from core.api.stubs.identity import IdentityStub


def test_phase0_identity_uses_explicit_permissions() -> None:
    import asyncio

    # Le test ne dépend pas de l’implémentation de stockage du stub.
    identity = IdentityStub()
    token = asyncio.run(identity.login("demo@tess.local", "pass"))
    user = asyncio.run(identity.validate_token(token.access_token))

    assert user is not None
    assert "*" not in user.permissions
    assert "tools:register" in user.permissions
    assert "emergency:*" in user.permissions


def test_explicit_scopes_resolve_to_domain_roles() -> None:
    service = PolicyService()

    assert service._resolve_roles(["emergency:dispatch"]) == {
        "user",
        "emergency_operator",
    }
    assert service._resolve_roles(["banking:read"]) == {
        "user",
        "banking_user",
    }
    assert "admin" not in service._resolve_roles(["tools:register"])
