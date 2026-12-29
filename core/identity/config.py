"""Configuration Identity — variables d'environnement uniquement, aucun secret en dur."""

from functools import lru_cache

from core.config.settings import IdentitySettings

_LOCAL_PASSWORD_AUTH_ENVIRONMENTS = frozenset({"development", "dev", "test", "testing"})


def local_password_auth_allowed(*, environment: str, oidc_client_id: str | None) -> bool:
    """Allow the local identity stub only in non-production development environments."""
    return (
        environment.strip().lower() in _LOCAL_PASSWORD_AUTH_ENVIRONMENTS
        and not (oidc_client_id or "").strip()
    )


@lru_cache
def get_settings() -> IdentitySettings:
    return IdentitySettings()
