"""Mini-orchestrateur domaine — routage interne sans modifier le Core."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.base.registry import InMemoryAgentRegistry
from core.registry.tool_registry import InMemoryToolRegistry


@dataclass
class MiniOrchestrator(BaseAgent):
    """Coordonne les agents d'un même domaine via mots-clés."""

    _id: str
    _name: str
    _domain: str
    _description: str
    _sub_agents: list[BaseAgent]
    _permissions: list[str] | None = None
    _scope: list[str] | None = None
    _keywords: list[str] | None = None
    _risk_level: str = "MEDIUM"
    _registry: InMemoryAgentRegistry = field(init=False)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, None)
        self._registry = InMemoryAgentRegistry()
        for agent in self._sub_agents:
            self._registry.register(agent)
        self._definition = AgentDefinition(
            id=self._id,
            name=self._name,
            domain=self._domain,
            description=self._description,
            permissions=self._permissions or [f"{self._domain}:read", f"{self._domain}:coordinate"],
            # Expose the exact delegated capabilities to the central planner;
            # MiniOrchestrator still executes them only through its sub-agent.
            tools=sorted(
                {"capability_routing", "domain_delegation"}
                | {
                    tool
                    for agent in self._sub_agents
                    for tool in agent.definition.tools
                }
            ),
            scope=self._scope or [self._domain],
            can=[
                "router une intention vers le sous-agent approprié",
                "déléguer handle() au spécialiste domaine",
                "agréger le résultat pour l'orchestrateur Core",
            ],
            cannot=[
                "contourner les permissions des sous-agents",
                "exécuter des tools directement sans délégation",
                "modifier le registre Core global",
            ],
            priority_handling=["P0", "P1", "P2", "P3", "P4"],
            risk_level=self._risk_level,  # type: ignore[arg-type]
            has_mini_orchestrator=True,
            keywords=self._keywords or [],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    def _select_agent(self, intent: str) -> BaseAgent | None:
        matches = self._registry.find_by_keyword(intent)
        if matches:
            return matches[0]  # type: ignore[return-value]
        return self._sub_agents[0] if self._sub_agents else None

    def bind_tool_registry(self, registry: InMemoryToolRegistry) -> None:
        """Propage le registre partagé aux spécialistes qui exécutent des tools."""
        for agent in self._sub_agents:
            bind = getattr(agent, "bind_tool_registry", None)
            if callable(bind):
                bind(registry)

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        selected = self._select_agent(input.intent)
        if selected is None:
            return AgentHandleResult(
                agent_id=self._definition.id,
                status="REJECTED",
                message=f"Aucun sous-agent disponible pour {self._definition.domain}.",
            )
        result = await selected.handle(input)
        return AgentHandleResult(
            agent_id=self._definition.id,
            status="DELEGATED",
            message=f"{self._definition.name} a délégué à {selected.definition.name}.",
            delegated_to=[selected.definition.id],
            output={
                "orchestrator": self._definition.id,
                "selected_agent": selected.definition.id,
                "sub_result": {
                    "status": result.status,
                    "message": result.message,
                    "output": result.output,
                },
            },
        )

    async def health(self) -> dict[str, str]:
        unhealthy: list[str] = []
        for agent in self._sub_agents:
            h = await agent.health()
            if h.get("status") != "healthy":
                unhealthy.append(agent.definition.id)
        if unhealthy:
            return {
                "status": "degraded",
                "details": f"Sous-agents dégradés: {', '.join(unhealthy)}",
            }
        return {
            "status": "healthy",
            "details": f"{self._definition.name} — {len(self._sub_agents)} sous-agents OK",
        }
