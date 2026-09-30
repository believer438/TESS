"""Planning Agent stub — décomposition de tâches et graphe d'exécution."""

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
    """Plan d'exécution produit par le Planning Agent."""

    plan_id: str
    mission_id: str
    tasks: list[MissionTask]
    parallel_groups: list[list[str]]
    estimated_duration_seconds: int
    rationale: str


class PlanningAgent(AgentPlugin):
    """
    Agent de planification stub — décompose une intention en graphe de tâches.

    Phase 0 : règles heuristiques par type de mission.
    Phase ultérieure : remplacement par LLM + capability matching.
    """

    PLANNING_AGENT_ID = "planning-agent"

    def __init__(self, agent_registry: AgentRegistry | None = None) -> None:
        self._registry = agent_registry

    @property
    def definition(self) -> AgentDefinition:
        return AgentDefinition(
            agent_id=self.PLANNING_AGENT_ID,
            name="Planning Agent",
            version="1.0.0",
            description="Construit les plans d'exécution et graphes de tâches",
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
        return AgentHandleResult(
            agent_id=self.PLANNING_AGENT_ID,
            status="COMPLETED",
            message=f"Plan généré: {len(plan.tasks)} tâches",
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
        """Construit un plan d'exécution avec dépendances."""
        builders = {
            MissionType.FIRE_EMERGENCY: self._plan_fire_emergency,
            MissionType.MEDICAL_ASSISTANCE: self._plan_medical,
            MissionType.LEGAL_ASSISTANCE: self._plan_legal,
            MissionType.NAVIGATION: self._plan_navigation,
            MissionType.COMMERCE: self._plan_commerce,
        }
        builder = builders.get(mission_type, self._plan_generic)
        tasks = builder(mission_id, intent, agents, priority)

        parallel_groups = self._compute_parallel_groups(tasks)

        return ExecutionPlan(
            plan_id=f"pln_{uuid4().hex[:12]}",
            mission_id=mission_id,
            tasks=tasks,
            parallel_groups=parallel_groups,
            estimated_duration_seconds=sum(t.timeout_seconds for t in tasks),
            rationale=f"Plan {mission_type.value} — {len(tasks)} tâches, "
            f"{len(parallel_groups)} vagues",
        )

    def _compute_parallel_groups(self, tasks: list[MissionTask]) -> list[list[str]]:
        """Calcule les groupes de tâches exécutables en parallèle."""
        from core.mission.task_graph import TaskGraph

        # Le calcul des vagues est une lecture de planification. Il ne doit
        # pas marquer les vraies tâches comme SUCCESS avant l'exécution.
        graph = TaskGraph([task.model_copy(deep=True) for task in tasks])
        groups: list[list[str]] = []
        completed: set[str] = set()

        while len(completed) < len(tasks):
            ready = [
                t.task_id
                for t in graph.get_ready_tasks()
                if t.task_id not in completed
            ]
            if not ready:
                break
            groups.append(ready)
            for tid in ready:
                graph.mark_completed(tid)
                completed.add(tid)

        return groups

    def _make_task(
        self,
        mission_id: str,
        capability: str,
        agent: str,
        priority: MissionPriority,
        dependencies: list[str] | None = None,
        input_data: dict[str, Any] | None = None,
    ) -> MissionTask:
        return MissionTask(
            mission_id=mission_id,
            capability=capability,
            assigned_agent=agent,
            dependencies=dependencies or [],
            priority=priority,
            input=input_data or {},
        )

    def _plan_fire_emergency(
        self,
        mission_id: str,
        intent: str,
        agents: list[str],
        priority: MissionPriority,
    ) -> list[MissionTask]:
        location_agent = self._pick_agent(agents, "location", "location-agent")
        emergency_agent = self._pick_agent(agents, "emergency", "emergency-agent")
        comm_agent = self._pick_agent(agents, "communication", "communication-agent")

        t1 = self._make_task(
            mission_id, "resolve_location", location_agent, priority,
            input_data={"intent": intent},
        )
        t2 = self._make_task(
            mission_id, "classify_emergency", emergency_agent, priority,
            input_data={"intent": intent, "incident_type": "FIRE"},
        )
        t3 = self._make_task(
            mission_id, "contact_service", comm_agent, priority,
            dependencies=[t1.task_id, t2.task_id],
            input_data={"channel": "emergency"},
        )
        return [t1, t2, t3]

    def _plan_medical(
        self,
        mission_id: str,
        intent: str,
        agents: list[str],
        priority: MissionPriority,
    ) -> list[MissionTask]:
        location_agent = self._pick_agent(agents, "location", "location-agent")
        medical_agent = self._pick_agent(agents, "medical", "medical-agent")
        comm_agent = self._pick_agent(agents, "communication", "communication-agent")

        t1 = self._make_task(
            mission_id, "resolve_location", location_agent, priority,
            input_data={"intent": intent},
        )
        t2 = self._make_task(
            mission_id, "assess_medical", medical_agent, priority,
            dependencies=[t1.task_id],
            input_data={"intent": intent},
        )
        t3 = self._make_task(
            mission_id, "find_hospital", medical_agent, priority,
            dependencies=[t1.task_id, t2.task_id],
        )
        t4 = self._make_task(
            mission_id, "contact_hospital", comm_agent, priority,
            dependencies=[t3.task_id],
        )
        return [t1, t2, t3, t4]

    def _plan_legal(
        self,
        mission_id: str,
        intent: str,
        agents: list[str],
        priority: MissionPriority,
    ) -> list[MissionTask]:
        legal_agent = self._pick_agent(agents, "legal", "legal-triage-agent")
        doc_agent = self._pick_agent(agents, "document", "document-agent")

        t1 = self._make_task(
            mission_id, "legal_triage", legal_agent, priority,
            input_data={"intent": intent},
        )
        t2 = self._make_task(
            mission_id, "analyze_documents", doc_agent, priority,
            dependencies=[t1.task_id],
        )
        return [t1, t2]

    def _plan_navigation(
        self,
        mission_id: str,
        intent: str,
        agents: list[str],
        priority: MissionPriority,
    ) -> list[MissionTask]:
        nav_agent = self._pick_agent(agents, "navigation", "navigation-agent")
        traffic_agent = self._pick_agent(agents, "traffic", "traffic-agent")

        t1 = self._make_task(
            mission_id, "resolve_destination", nav_agent, priority,
            input_data={"intent": intent},
        )
        t2 = self._make_task(
            mission_id, "check_traffic", traffic_agent, priority,
            dependencies=[t1.task_id],
        )
        t3 = self._make_task(
            mission_id, "compute_route", nav_agent, priority,
            dependencies=[t1.task_id, t2.task_id],
        )
        return [t1, t2, t3]

    def _plan_commerce(
        self,
        mission_id: str,
        intent: str,
        agents: list[str],
        priority: MissionPriority,
    ) -> list[MissionTask]:
        commerce_agent = self._pick_agent(agents, "commerce", "commerce-agent")
        lower = intent.lower()
        capability = "search_products"
        if "panier" in lower:
            capability = "get_cart"
        elif any(token in lower for token in ("coupon", "promo", "code de réduction", "code promo")):
            capability = "validate_coupon"
        elif any(token in lower for token in ("prix final", "calcule le prix", "aperçu du prix")):
            capability = "preview_price"
        elif any(token in lower for token in ("offre", "vendeur", "compar")):
            capability = "get_product_offers"
        elif "catégorie" in lower or "categories" in lower:
            capability = "list_categories"
        elif "marque" in lower or "brands" in lower:
            capability = "list_brands"
        elif any(token in lower for token in ("avis", "note", "étoile", "rating", "reviews")):
            capability = "get_product_reviews" if any(token in lower for token in ("avis", "reviews")) else "get_product_rating"
        t1 = self._make_task(
            mission_id, capability, commerce_agent, priority,
            input_data={"intent": intent},
        )
        return [t1]

    def _plan_generic(
        self,
        mission_id: str,
        intent: str,
        agents: list[str],
        priority: MissionPriority,
    ) -> list[MissionTask]:
        agent = agents[0] if agents else "supervisor-agent"
        return [
            self._make_task(
                mission_id, "process_intent", agent, priority,
                input_data={"intent": intent},
            )
        ]

    def _pick_agent(self, agents: list[str], keyword: str, fallback: str) -> str:
        for agent_id in agents:
            if keyword in agent_id.lower():
                return agent_id
        if agents:
            return agents[0]
        return fallback
