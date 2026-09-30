"""Configuration de l'API Gateway."""

from functools import lru_cache

from core.config.settings import ApiSettings


class Settings(ApiSettings):
    """Alias rétrocompatible — préférer `core.config.get_settings().api`."""


@lru_cache
def get_settings() -> Settings:
    return Settings()
