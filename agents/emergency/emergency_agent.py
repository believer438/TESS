"""Emergency Agent — mini-orchestrateur du domaine urgence."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.emergency.workflows.fire_incident import run_fire_incident_workflow
from agents.emergency.workflows.medical_emergency import run_medical_emergency_workflow
from core.events.bus import AsyncEventBus
from agents.base.registry import InMemoryAgentRegistry

_KNOWN_WORKFLOWS = frozenset({"fire_incident", "medical_emergency", "generic_emergency"})


@dataclass
class EmergencyOrchestratorContext:
    registry: InMemoryAgentRegistry
    event_bus: AsyncEventBus | None
    mission_id: str
    correlation_id: str
    intent: str
    base_context: dict[str, Any]

    def build_input(self, action: str, extra: dict[str, Any] | None = None) -> AgentHandleInput:
        ctx = {**self.base_context, **(extra or {}), "action": action}
        if "location" not in ctx and "coordinates" in self.base_context:
            coords = self.base_context["coordinates"]
            ctx["location"] = coords.get("label", "Goma, RDC") if isinstance(coords, dict) else str(coords)
        return AgentHandleInput(
            intent=self.intent,
            context=ctx,
            mission_id=self.mission_id,
            correlation_id=self.correlation_id,
        )


@dataclass
class EmergencyAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    registry: InMemoryAgentRegistry | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="emergency-agent",
            name="Emergency Agent",
            domain="emergency",
            description="Orchestrateur domaine urgence — coordination secours et alertes P0.",
            permissions=["emergency:*"],
            tools=["alert_services", "locate_incident", "dispatch_unit", "run_workflow"],
            scope=["emergency"],
            can=[
                "détecter le type d'urgence",
                "lancer fire_incident ou medical_emergency",
                "déléguer aux agents spécialisés",
                "publier des événements de workflow",
            ],
            cannot=[
                "contacter directement les services externes",
                "contourner confirmation pour actions P0",
                "opérer sans audit final",
            ],
            priority_handling=["P0", "P1"],
            keywords=["urgence", "emergency", "secours", "danger", "accident"],
            risk_level="CRITICAL",
            has_mini_orchestrator=True,
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        if not self.registry:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Registre agents non configuré pour l'orchestrateur urgence.",
            )

        workflow = self._select_workflow(input.context)
        if workflow is None:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message=(
                    "Aucun workflow d’urgence n’a été sélectionné explicitement "
                    "par le cerveau."
                ),
                output={"reason": "workflow_selection_required"},
            )
        ctx = EmergencyOrchestratorContext(
            registry=self.registry,
            event_bus=self.event_bus,
            mission_id=input.mission_id,
            correlation_id=input.correlation_id,
            intent=input.intent,
            base_context=input.context,
        )

        await self.emit(
            "emergency.workflow.started",
            input.correlation_id,
            {"workflow": workflow, "mission_id": input.mission_id},
        )

        if workflow == "fire_incident":
            result = await run_fire_incident_workflow(ctx)
            delegated = ["fire-agent", "location-agent", "communication-agent", "audit-agent"]
        elif workflow == "medical_emergency":
            result = await run_medical_emergency_workflow(ctx)
            delegated = ["medical-agent", "location-agent", "audit-agent"]
        else:
            result = await self._generic_emergency(ctx)
            delegated = ["security-agent"]

        await self.emit(
            "emergency.workflow.completed",
            input.correlation_id,
            {"workflow": workflow, "result_summary": result.get("status"), "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="DELEGATED",
            message=f"Workflow {workflow} exécuté.",
            delegated_to=delegated,
            output={"workflow": workflow, "orchestration": result},
        )

    @staticmethod
    def _select_workflow(context: dict[str, Any]) -> str | None:
        """Valide uniquement un identifiant de workflow déjà sélectionné."""
        requested = str(
            context.get("workflow") or context.get("selected_workflow") or ""
        ).strip()
        return requested if requested in _KNOWN_WORKFLOWS else None

    async def _generic_emergency(self, ctx: EmergencyOrchestratorContext) -> dict[str, Any]:
        security = ctx.registry.get("security-agent")
        reasoning = ctx.registry.get("reasoning-agent")
        steps: list[dict[str, Any]] = []

        for agent_id, agent in [("reasoning-agent", reasoning), ("security-agent", security)]:
            if not agent:
                continue
            handle_input = ctx.build_input("assess", extra={"domain": "emergency"})
            result = await agent.handle(handle_input)
            steps.append({"agent_id": agent_id, "status": result.status, "output": result.output})

        return {
            "workflow_id": "generic_emergency",
            "mission_id": ctx.mission_id,
            "results": steps,
            "status": "COMPLETED",
        }
