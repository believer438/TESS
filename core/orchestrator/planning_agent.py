"""Planification Core bornée par le cerveau LLM.

Le Core valide et exécute un plan ; il ne déduit pas un scénario métier à
partir du texte utilisateur. La planification cognitive est fournie par
``PlanningLLMAgent`` quand un modèle est disponible. Cette classe reste le
contrat d’agent et le garde-fou de secours : en l’absence de plan validé, elle
retourne explicitement une planification indisponible au lieu d’en inventer
une avec des mots-clés ou des types de mission.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from pydantic import BaseModel

from core.mission.models import MissionTask, MissionType
from core.registry.agent_registry import AgentDefinition, AgentPlugin, AgentRegistry
from core.types.common import (
    AgentHandleInput,
    AgentHandleResult,
    AgentStatus,
    MissionPriority,
    RiskLevel,
)


class ExecutionPlan(BaseModel):
    """Plan d’exécution produit par un modèle puis validé par le Core."""

    plan_id: str
    mission_id: str
    tasks: list[MissionTask]
    parallel_groups: list[list[str]]
    estimated_duration_seconds: int
    rationale: str


class PlanningAgent(AgentPlugin):
    """Contrat de planification sans interprétation lexicale du texte."""

    PLANNING_AGENT_ID = "planning-agent"

    def __init__(self, agent_registry: AgentRegistry | None = None) -> None:
        self._registry = agent_registry

    @property
    def definition(self) -> AgentDefinition:
        return AgentDefinition(
            agent_id=self.PLANNING_AGENT_ID,
            name="Planning Agent",
            version="1.0.0",
            description="Valide des plans d’exécution produits par le cerveau LLM",
            capabilities=[
                "task_decomposition",
                "dependency_resolution",
                "parallel_planning",
            ],
            supported_domains=["orchestration", "planning"],
            permissions=["plan:create", "plan:read"],
            risk_level=RiskLevel.LOW,
            status=AgentStatus.ONLINE,
        )

    async def health(self) -> dict[str, Any]:
        return {"status": "healthy", "agent_id": self.PLANNING_AGENT_ID}

    async def handle(self, input_data: AgentHandleInput) -> AgentHandleResult:
        plan = self.build_plan(
            mission_id=input_data.mission_id,
            intent=input_data.intent,
            mission_type=MissionType(
                input_data.context.get("mission_type", MissionType.GENERAL.value)
            ),
            agents=input_data.context.get("selected_agents", []),
            priority=MissionPriority(
                input_data.context.get("priority", MissionPriority.P3.value)
            ),
        )
        available = bool(plan.tasks)
        return AgentHandleResult(
            agent_id=self.PLANNING_AGENT_ID,
            status="COMPLETED" if available else "UNAVAILABLE",
            message=(
                f"Plan validé: {len(plan.tasks)} tâches"
                if available
                else "Aucun plan LLM validé n’est disponible"
            ),
            output=plan.model_dump(),
        )

    def build_plan(
        self,
        mission_id: str,
        intent: str,
        mission_type: MissionType,
        agents: list[str],
        priority: MissionPriority,
    ) -> ExecutionPlan:
        """Retourne un plan vide si aucun plan cognitif n’a été validé.

        Les arguments restent dans l’API pour compatibilité, mais ne servent
        pas à fabriquer des étapes. Choisir une étape depuis le texte serait
        une seconde intelligence artificielle heuristique et pourrait
        déclencher le mauvais outil.
        """
        del intent, mission_type, agents, priority
        return ExecutionPlan(
            plan_id=f"pln_{uuid4().hex[:12]}",
            mission_id=mission_id,
            tasks=[],
            parallel_groups=[],
            estimated_duration_seconds=0,
            rationale="",
        )

    @staticmethod
    def _compute_parallel_groups(tasks: list[MissionTask]) -> list[list[str]]:
        """Calcule les vagues d’un plan déjà validé, sans modifier ses tâches."""
        remaining = {task.task_id: task for task in tasks}
        completed: set[str] = set()
        groups: list[list[str]] = []
        while remaining:
            ready = [
                task.task_id
                for task in remaining.values()
                if all(dep in completed for dep in task.dependencies)
            ]
            if not ready:
                return groups
            groups.append(ready)
            for task_id in ready:
                completed.add(task_id)
                remaining.pop(task_id, None)
        return groups
