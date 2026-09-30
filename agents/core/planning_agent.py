"""Planning Agent — séquençage d'actions et plans de mission."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus


@dataclass
class PlanningAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="planning-agent",
            name="Planning Agent",
            domain="core",
            description="Planification de tâches et séquençage d'actions.",
            permissions=["core:plan"],
            tools=["create_plan", "schedule_task"],
            scope=["core", "planning"],
            can=[
                "construire un plan d'actions ordonné",
                "estimer des dépendances entre tâches",
                "prioriser selon P0–P4",
            ],
            cannot=[
                "exécuter directement des tools",
                "contourner la policy engine",
                "allouer des ressources externes",
            ],
            keywords=["planifier", "plan", "organiser", "schedule"],
            risk_level="LOW",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        domain = str(input.context.get("domain", "general"))
        priority = str(input.context.get("priority", "P2"))
        steps = self._build_plan(domain, priority, input.intent)

        output = {
            "plan_id": f"plan_{input.mission_id}",
            "domain": domain,
            "priority": priority,
            "steps": steps,
            "estimated_steps": len(steps),
            "mission_id": input.mission_id,
        }

        await self.emit(
            "agent.planning.created",
            input.correlation_id,
            {"plan": output, "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=f"Plan créé avec {len(steps)} étape(s).",
            output=output,
        )

    def _build_plan(self, domain: str, priority: str, intent: str) -> list[dict]:
        base = [
            {"id": "classify", "action": "classify_intent", "agent_hint": "reasoning-agent"},
            {"id": "policy", "action": "evaluate_policy", "agent_hint": "security-agent"},
        ]

        if domain in ("emergency", "medical"):
            base.extend(
                [
                    {"id": "triage", "action": "assess_severity", "agent_hint": f"{domain}-agent"},
                    {"id": "locate", "action": "get_user_location", "agent_hint": "location-agent"},
                    {"id": "coordinate", "action": "dispatch", "agent_hint": "emergency-agent"},
                    {"id": "audit", "action": "log_action", "agent_hint": "audit-agent"},
                ]
            )
        else:
            base.append(
                {"id": "execute", "action": "delegate_domain", "agent_hint": f"{domain}-agent"}
            )

        if priority in ("P0", "P1"):
            base.insert(0, {"id": "escalate", "action": "flag_priority", "agent_hint": "security-agent"})

        return base
