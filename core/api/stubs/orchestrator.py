"""Stub Orchestrator — délégation vers TESS Core."""

from datetime import UTC, datetime
from uuid import uuid4

from core.api.schemas import (
    ChatMessageResponse,
    MissionPriority,
    MissionSchema,
    MissionStatus,
    TraceContext,
    UserContext,
)
from core.api.stubs.policy import PolicyStub


class OrchestratorStub:
    """Simule l'orchestrateur central — aucun accès direct aux intégrations."""

    def __init__(self, policy: PolicyStub) -> None:
        self._policy = policy
        self._missions: dict[str, MissionSchema] = {}
        self._contexts: dict[str, dict] = {}

    def _classify_domain(self, text: str) -> str:
        lower = text.lower()
        keywords = {
            "emergency": ["incendie", "fire", "urgence", "emergency"],
            "traffic": ["trafic", "traffic", "embouteillage"],
            "banking": ["banque", "bank", "solde", "paiement"],
            "services": ["domotique", "maison", "lumière"],
        }
        for domain, terms in keywords.items():
            if any(t in lower for t in terms):
                return domain
        return "general"

    def _classify_risk(self, text: str) -> str:
        lower = text.lower()
        if any(k in lower for k in ["incendie", "fire", "mort", "accident grave"]):
            return "CRITICAL"
        if any(k in lower for k in ["ambulance", "hôpital", "agression"]):
            return "HIGH"
        if any(k in lower for k in ["trafic", "retard"]):
            return "MEDIUM"
        return "LOW"

    async def process_message(
        self,
        text: str,
        user: UserContext,
        trace: TraceContext,
    ) -> ChatMessageResponse:
        # This compatibility object is deliberately fail-closed. The live
        # application uses TessOrchestrator + LLM Gateway; this legacy stub
        # must never invent an intent, mission, or simulated completion.
        return ChatMessageResponse(
            request_id=trace.request_id,
            session_id=user.session_id,
            reply="TESS est temporairement indisponible : ce chemin legacy ne fournit pas de cerveau LLM connecté. Aucune action externe n’a été exécutée.",
            mission_id=None,
            requires_confirmation=False,
            policy={"allowed": False, "reason": "LEGACY_ORCHESTRATOR_STUB"},
            data={"legacy_stub": True, "status": "UNAVAILABLE"},
        )

    async def get_context(self, session_id: str) -> dict | None:
        return self._contexts.get(session_id)

    async def list_missions(self, status: MissionStatus | None = None) -> list[MissionSchema]:
        missions = list(self._missions.values())
        if status:
            missions = [m for m in missions if m.status == status]
        return missions

    async def get_mission(self, mission_id: str) -> MissionSchema | None:
        return self._missions.get(mission_id)

    async def create_mission(
        self,
        title: str,
        description: str,
        priority: MissionPriority,
        assigned_agents: list[str],
        trace: TraceContext,
    ) -> MissionSchema:
        mission_id = f"msn_{uuid4().hex[:12]}"
        now = datetime.now(UTC)
        mission = MissionSchema(
            mission_id=mission_id,
            title=title,
            description=description,
            priority=priority,
            status=MissionStatus.CREATED,
            intent_id=f"int_{uuid4().hex[:8]}",
            assigned_agents=assigned_agents,
            created_at=now,
            updated_at=now,
        )
        self._missions[mission_id] = mission
        return mission

    async def update_mission_status(
        self, mission_id: str, status: MissionStatus
    ) -> MissionSchema | None:
        mission = self._missions.get(mission_id)
        if not mission:
            return None
        updated = mission.model_copy(
            update={"status": status, "updated_at": datetime.now(UTC)}
        )
        self._missions[mission_id] = updated
        return updated

    async def delete_mission(self, mission_id: str) -> bool:
        return self._missions.pop(mission_id, None) is not None

    async def health(self) -> dict:
        return {
            "status": "ONLINE",
            "missions_count": len(self._missions),
            "active_sessions": len(self._contexts),
        }
