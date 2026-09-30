"""Package agents Python TESS — plug-and-play, Phase 0."""

from agents.bootstrap import (
    CoreEmergencyBootstrap,
    bootstrap_all_agents,
    bootstrap_core_emergency,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "CoreEmergencyBootstrap",
    "bootstrap_all_agents",
    "bootstrap_core_emergency",
]
