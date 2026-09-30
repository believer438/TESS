from jose import jwt

from core.identity.security import create_access_token
from core.identity.config import get_settings


def test_organization_claim_is_available_to_rls_as_tenant_claim() -> None:
    settings = get_settings()
    token = create_access_token(
        user_id="00000000-0000-0000-0000-000000000001",
        session_id="00000000-0000-0000-0000-000000000002",
        organization_id="00000000-0000-0000-0000-000000000003",
    )
    claims = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        audience=settings.audience,
        issuer=settings.issuer,
    )
    assert claims["oid"] == claims["tenant_id"]
