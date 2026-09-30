"""Configuration modulaire TESS."""

from core.config.env import ENV_MODULE_NAMES, PROJECT_ROOT, env_module_paths
from core.config.settings import (
    AIProviderName,
    AISettings,
    ApiSettings,
    ConnectorSettings,
    IdentitySettings,
    MobileSettings,
    PlatformSettings,
    SecuritySettings,
    TessSettings,
    VectorBackend,
    VoiceSettings,
    get_settings,
)

__all__ = [
    "AIProviderName",
    "AISettings",
    "ApiSettings",
    "ConnectorSettings",
    "ENV_MODULE_NAMES",
    "IdentitySettings",
    "MobileSettings",
    "PlatformSettings",
    "PROJECT_ROOT",
    "SecuritySettings",
    "TessSettings",
    "VectorBackend",
    "VoiceSettings",
    "env_module_paths",
    "get_settings",
]
