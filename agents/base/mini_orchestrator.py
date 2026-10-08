"""Mini-orchestrateur domaine — délégation par capacité validée."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.base.registry import InMemoryAgentRegistry
from core.registry.tool_registry import InMemoryToolRegistry


@dataclass
class MiniOrchestrator(BaseAgent):
    """Coordonne des agents sans interpréter le texte utilisateur."""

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

    def _select_agent(self, input_data: AgentHandleInput) -> BaseAgent | None:
        """Résout uniquement une référence explicite fournie par le cerveau.

        Le texte ne doit jamais devenir un routeur local. Un domaine avec
        plusieurs spécialistes attend donc un ``sub_agent_id`` ou une
        ``capability`` validée par le plan ; en l'absence de cette référence,
        la délégation est refusée plutôt que devinée.
        """
        context = input_data.context if isinstance(input_data.context, dict) else {}
        requested_id = next(
            (
                str(context.get(key)).strip()
                for key in ("sub_agent_id", "selected_agent", "agent_id")
                if str(context.get(key) or "").strip()
            ),
            "",
        )
        if requested_id:
            selected = self._registry.get(requested_id)
            if selected is not None:
                return selected  # type: ignore[return-value]

        capability = str(
            context.get("capability") or context.get("tool_id") or ""
        ).strip()
        if capability:
            matches = [
                agent
                for agent in self._sub_agents
                if capability in (agent.definition.tools or [])
            ]
            if len(matches) == 1:
                return matches[0]

        if len(self._sub_agents) == 1:
            return self._sub_agents[0]
        return None

    def bind_tool_registry(self, registry: InMemoryToolRegistry) -> None:
        """Propage le registre partagé aux spécialistes qui exécutent des tools."""
        for agent in self._sub_agents:
            bind = getattr(agent, "bind_tool_registry", None)
            if callable(bind):
                bind(registry)

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        selected = self._select_agent(input)
        if selected is None:
            return AgentHandleResult(
                agent_id=self._definition.id,
                status="REJECTED",
                message=(
                    "Aucun sous-agent explicite n'a été sélectionné par le "
                    f"cerveau pour le domaine {self._definition.domain}."
                ),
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
