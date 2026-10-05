"""Factory stub Phase 0 — alignée sur BaseAgent et AgentDefinition TESS."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent

RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
Priority = Literal["P0", "P1", "P2", "P3", "P4"]


@dataclass
class CreateAgentStubOptions:
    id: str
    name: str
    domain: str
    description: str
    permissions: list[str] | None = None
    tools: list[str] | None = None
    scope: list[str] | None = None
    can: list[str] | None = None
    cannot: list[str] | None = None
    priority_handling: list[str] | None = None
    risk_level: RiskLevel = "LOW"
    has_mini_orchestrator: bool = False
    keywords: list[str] | None = None
    accept_message: str | None = None


def _default_can(domain: str) -> list[str]:
    return [
        f"consulter les données du domaine {domain}",
        "préparer une réponse via les tools déclarés",
        "classifier l'intention utilisateur",
    ]


def _default_cannot() -> list[str]:
    return [
        "accéder directement aux intégrations ou bases externes",
        "confirmer achat, paiement, appel ou urgence (Phase 0)",
        "contourner PolicyEngine ou permissions",
        "exposer des secrets ou identifiants",
    ]


@dataclass
class StubAgent(BaseAgent):
    """Agent stub générique Phase 0."""

    _options: CreateAgentStubOptions
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        opts = self._options
        BaseAgent.__init__(self, None)
        self._definition = AgentDefinition(
            id=opts.id,
            name=opts.name,
            domain=opts.domain,
            description=opts.description,
            permissions=opts.permissions or [f"{opts.domain}:read"],
            tools=opts.tools or [],
            scope=opts.scope or [opts.domain],
            can=opts.can or _default_can(opts.domain),
            cannot=opts.cannot or _default_cannot(),
            priority_handling=opts.priority_handling or ["P0", "P1", "P2", "P3", "P4"],
            risk_level=opts.risk_level,
            has_mini_orchestrator=opts.has_mini_orchestrator,
            keywords=opts.keywords or [],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        message = self._options.accept_message or (
            f"{self._definition.name} n’est pas implémenté : aucune action réelle "
            "n’a été exécutée."
        )
        return AgentHandleResult(
            agent_id=self._definition.id,
            status="ACCEPTED",
            message=message,
            output={
                "domain": self._definition.domain,
                "mission_id": input.mission_id,
                "stub": True,
                "phase": "PHASE_0",
            },
        )

    async def health(self) -> dict[str, str | bool]:
        return {
            "status": "degraded",
            "implemented": False,
            "details": "Agent déclaré mais logique métier non implémentée",
        }


def create_agent_stub(options: CreateAgentStubOptions) -> StubAgent:
    """Crée un agent stub plug-and-play."""
    return StubAgent(_options=options)
