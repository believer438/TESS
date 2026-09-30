"""Configuration Identity — variables d'environnement uniquement, aucun secret en dur."""

from functools import lru_cache

from core.config.settings import IdentitySettings


@lru_cache
def get_settings() -> IdentitySettings:
    return IdentitySettings()
