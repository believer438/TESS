"""Configuration IA TESS — clés et modèles uniquement via variables d'environnement."""

from functools import lru_cache

from core.config.settings import AIProviderName, AISettings, VectorBackend

__all__ = [
    "AIProviderName",
    "AISettings",
    "VectorBackend",
    "get_ai_settings",
]


@lru_cache
def get_ai_settings() -> AISettings:
    return AISettings()
