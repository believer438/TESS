"""Runtime d'autonomie contrôlée de TESS.

Ce package fournit les primitives de contrôle, pas une conscience artificielle :
messages authentifiés, budget d'exécution, approbation humaine et arrêt externe.
"""

from core.autonomy.gatekeeper import AutonomyGatekeeper, HumanApprovalStore
from core.autonomy.models import (
    ApprovalRequest,
    AutonomyBudget,
    AutonomyLevel,
    AutonomyPlan,
    AutonomyStep,
    GatekeeperState,
)
from core.autonomy.runtime import AutonomousRuntime, RetryableStepError, RuntimeResult
from core.autonomy.secure_bus import SecureAgentBus, SignedAgentMessage

__all__ = [
    "ApprovalRequest",
    "AutonomyBudget",
    "AutonomyGatekeeper",
    "AutonomyLevel",
    "AutonomyPlan",
    "AutonomyStep",
    "AutonomousRuntime",
    "GatekeeperState",
    "HumanApprovalStore",
    "RetryableStepError",
    "RuntimeResult",
    "SecureAgentBus",
    "SignedAgentMessage",
]
