"""FollowUpAgent — inscrit un suivi corrélé à une mission ou une tâche TESS."""

from __future__ import annotations

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.tasks.followups import FollowUpService


class FollowUpAgent(BaseAgent):
    def __init__(self, event_bus=None) -> None:
        super().__init__(event_bus)
        self._service: FollowUpService | None = None

    @property
    def definition(self) -> AgentDefinition:
        return AgentDefinition(
            id="follow-up-agent",
            name="FollowUpAgent",
            domain="followups",
            description="Suit une mission ou une tâche et réagit à son événement de fin.",
            permissions=["followups:read", "followups:create", "followups:manage"],
            tools=["follow_up.create", "follow_up.list", "follow_up.cancel"],
            scope=["follow_up", "tasks"],
            can=["créer un suivi corrélé à une mission ou une tâche", "retourner l'état déclenché par un événement"],
            cannot=["inventer la fin d'un traitement", "interroger directement une intégration externe"],
            priority_handling=["P0", "P1", "P2", "P3", "P4"],
            risk_level="LOW",
            keywords=["préviens-moi quand", "préviens moi quand", "suis cette tâche", "tiens-moi au courant", "suivi", "follow-up"],
        )

    def bind_follow_up_service(self, service: FollowUpService) -> None:
        self._service = service

    async def health(self) -> dict[str, str]:
        return {"status": "healthy" if self._service else "degraded", "details": "FollowUpService lié" if self._service else "FollowUpService non lié"}

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        if self._service is None:
            return AgentHandleResult(agent_id=self.definition.id, status="REJECTED", message="Le service de suivi n’est pas initialisé.", output={"provider_state": "UNAVAILABLE"})
        user_id = str(input.context.get("user_id", ""))
        mission_id = input.mission_id or (input.context.get("mission") or {}).get("mission_id")
        task_id = input.context.get("task_id")
        if not user_id or not mission_id and not task_id:
            return AgentHandleResult(agent_id=self.definition.id, status="REJECTED", message="Une mission ou une tâche à suivre est requise.", output={"provider_state": "LOCAL_SERVICE"})
        item = await self._service.create(user_id=user_id, description=input.intent, mission_id=mission_id, task_id=task_id)
        await self.emit("FOLLOW_UP_CREATED", input.correlation_id, item.model_dump(mode="json"))
        return AgentHandleResult(agent_id=self.definition.id, status="ACCEPTED", message="Suivi créé : TESS te préviendra lorsqu’un événement de fin sera reçu.", output={"follow_up": item.model_dump(mode="json"), "provider_state": "LOCAL_SERVICE"})


follow_up_agent = FollowUpAgent()

__all__ = ["FollowUpAgent", "follow_up_agent"]
