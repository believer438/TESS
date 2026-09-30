"""MobileAgent — stub agent pour orchestration UI mobile TESS."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional


SheetAction = Literal["collapse", "half", "expand"]
AgentStatus = Literal["ACCEPTED", "REJECTED", "PENDING"]


@dataclass
class AgentHandleInput:
    """Entrée standard d'un agent TESS."""

    message: str
    mission_id: Optional[str] = None
    context: dict[str, Any] = field(default_factory=dict)
    screen: Optional[str] = None
    sheet_state: Optional[str] = None


@dataclass
class AgentHandleResult:
    """Résultat standard d'un agent TESS."""

    agent_id: str
    status: AgentStatus
    message: str
    output: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentDefinition:
    """Manifest minimal MobileAgent."""

    id: str = "mobile-agent"
    name: str = "Mobile Agent"
    version: str = "0.1.0"
    domain: str = "mobile"
    description: str = (
        "Coordonne l'état du TessSheet, le routage chat mobile "
        "et les actions UI déclenchées par l'orchestrateur."
    )
    permissions: list[str] = field(default_factory=lambda: ["mobile:read", "mobile:ui"])
    tools: list[str] = field(default_factory=lambda: ["sheet_control", "chat_route"])
    scope: list[str] = field(default_factory=lambda: ["mobile"])
    priority_handling: list[str] = field(
        default_factory=lambda: ["P0", "P1", "P2", "P3", "P4"]
    )
    risk_level: str = "LOW"
    status: str = "ENABLED"


class MobileAgent:
    """Stub plug-and-play — prêt à brancher sur FastAPI / TESS Core."""

    def __init__(self) -> None:
        self.definition = AgentDefinition()

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        """Traite une requête mobile (chat, wake, navigation panel)."""
        sheet_action: SheetAction = "expand"
        if input.context.get("wake") is False:
            sheet_action = "half"

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=(
                f"{self.definition.name} a reçu la demande "
                "et prépare une réponse pour l'interface mobile."
            ),
            output={
                "domain": self.definition.domain,
                "mission_id": input.mission_id,
                "stub": True,
                "sheet_action": sheet_action,
                "screen": input.screen or "chat",
                "reply_hint": self._build_reply_hint(input.message),
            },
        )

    async def health(self) -> dict[str, str]:
        return {"status": "healthy", "details": f"{self.definition.name} operational"}

    def _build_reply_hint(self, message: str) -> str:
        preview = message.strip()[:120]
        return f"[MobileAgent stub] Traitement de : « {preview} »"
