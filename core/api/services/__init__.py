"""Services API — adaptateurs vers le Core TESS."""

from core.api.services.identity import IdentityService
from core.api.services.orchestrator import OrchestratorService
from core.api.services.policy import PolicyService

__all__ = [
    "IdentityService",
    "OrchestratorService",
    "PolicyService",
    "create_app_state",
]


def __getattr__(name: str):
    if name == "create_app_state":
        from core.api.services.bootstrap import create_app_state

        return create_app_state
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
