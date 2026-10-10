"""Context Engine — assemble le contexte et résout les références déictiques."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from core.memory import MemorySystem
from core.types.common import MissionPriority
from core.types.context_models import (
    ConversationContext,
    ConversationTurn,
    DeviceContext,
    GeoContext,
    MissionContext,
    PositionContext,
    ResolvedReference,
    ScreenContext,
    TessContext,
    UserContext,
)


_REFERENCE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bl[àa]-bas\b", re.I), "displayed_destination"),
    (re.compile(r"\bici\b", re.I), "current_position"),
    (re.compile(r"\blui\b|\ble\b|\bella\b|\belle\b", re.I), "last_person"),
    (re.compile(r"\bappelle-le\b|\bappelle-la\b|\bl'appeler\b", re.I), "last_person_contact"),
    (re.compile(r"\bcet endroit\b|\bcette adresse\b", re.I), "displayed_destination"),
    (re.compile(r"\bce lieu\b", re.I), "displayed_destination"),
]


class ContextEngine:
    """
    Rassemble conversation, position, écran, user, mission, heure,
    device, permissions et geo. Résout « là-bas », « appelle-le », etc.
    """

    def __init__(self, memory: MemorySystem | None = None) -> None:
        self._contexts: dict[str, TessContext] = {}
        self.memory = memory or MemorySystem()

    def create_default(
        self,
        session_id: str,
        user_id: str,
        *,
        permissions: list[str] | None = None,
        device: DeviceContext | None = None,
    ) -> TessContext:
        effective_permissions = list(permissions) if permissions is not None else []
        ctx = TessContext(
            session_id=session_id,
            user=UserContext(
                user_id=user_id,
                session_id=session_id,
                permissions=effective_permissions,
            ),
            screen=ScreenContext(
                screen_id="chat",
                active_panel="chat-sheet",
                visible_sheets=["chat-sheet"],
            ),
            conversation=ConversationContext(conversation_id=f"conv_{session_id}"),
            device=device or DeviceContext(device_id=f"dev_{session_id[:8]}"),
            permissions=effective_permissions,
            timestamp=datetime.now(tz=ZoneInfo("Africa/Lubumbashi")),
        )
        self._contexts[session_id] = ctx
        return ctx

    def get(self, session_id: str, user_id: str | None = None) -> TessContext | None:
        """Retourne le contexte seulement s'il appartient au bon utilisateur."""
        context = self._contexts.get(session_id)
        if context is None:
            return None
        if user_id is not None and context.user.user_id != user_id:
            return None
        return context

    def set(self, session_id: str, context: TessContext) -> None:
        self._contexts[session_id] = context

    def assemble(self, session_id: str, user_id: str | None = None) -> TessContext | None:
        """Construit une vue contextuelle complète à partir des sources."""
        ctx = self.get(session_id, user_id)
        if ctx is None:
            return None

        ctx.timestamp = datetime.now(tz=ZoneInfo(ctx.user.timezone))
        ctx.permissions = list(ctx.user.permissions)

        if ctx.position.geo:
            ctx.geo = ctx.position.geo
        elif ctx.geo is None:
            ctx.geo = GeoContext(city="Goma")

        self._enrich_geo_from_memory(ctx)

        # Le contexte live est une fenêtre de travail, pas un historique
        # illimité. La mémoire durable reste consultable à la demande.
        turns = self.memory.conversation.get_turns(session_id)[-12:]
        ctx.conversation.turns = [
            ConversationTurn(
                role=t["role"],
                content=t["content"],
                entities=t.get("entities", {}),
            )
            for t in turns
        ]
        ctx.conversation.resolved_entities = (
            self.memory.conversation.get(session_id, "entities") or {}
        )

        prefs = {
            k: self.memory.user.get_preference(ctx.user.user_id, k)
            for k in self.memory.user.list_keys(ctx.user.user_id)
        }
        ctx.metadata["user_preferences"] = {k: v for k, v in prefs.items() if v is not None}

        if ctx.mission.mission_id:
            mission_state = self.memory.mission.get_mission_state(ctx.mission.mission_id)
            ctx.metadata["mission_state"] = mission_state

        return ctx

    def _enrich_geo_from_memory(self, ctx: TessContext) -> None:
        """Enrichit le contexte géo depuis GeoMemory (alimentée par local_graph)."""
        if ctx.geo is None:
            return

        city = ctx.geo.city or "Goma"
        place = self.memory.geo.lookup(city)
        if place is None:
            return

        ctx.geo.metadata["local_graph_node"] = place
        if ctx.geo.latitude is None and place.get("lat") is not None:
            ctx.geo.latitude = place.get("lat")
            ctx.geo.longitude = place.get("lon")
        if not ctx.geo.place_label:
            ctx.geo.place_label = place.get("name")
        if place.get("node_type") == "quarter" and not ctx.geo.district:
            ctx.geo.district = place.get("name")

    def update_screen(
        self,
        session_id: str,
        *,
        screen_id: str | None = None,
        active_panel: str | None = None,
        displayed_destination: dict[str, Any] | None = None,
        displayed_entity: dict[str, Any] | None = None,
    ) -> TessContext | None:
        ctx = self.get(session_id)
        if ctx is None:
            return None
        if screen_id:
            ctx.screen.screen_id = screen_id
        if active_panel:
            ctx.screen.active_panel = active_panel
        if displayed_destination is not None:
            ctx.screen.displayed_destination = displayed_destination
        if displayed_entity is not None:
            ctx.screen.displayed_entity = displayed_entity
        return ctx

    def update_position(
        self,
        session_id: str,
        *,
        latitude: float,
        longitude: float,
        accuracy_m: float | None = None,
    ) -> TessContext | None:
        ctx = self.get(session_id)
        if ctx is None:
            return None
        ctx.position = PositionContext(
            geo=GeoContext(
                latitude=latitude,
                longitude=longitude,
                accuracy_m=accuracy_m,
            )
        )
        return ctx

    def record_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        entities: dict[str, Any] | None = None,
    ) -> None:
        turn = ConversationTurn(role=role, content=content, entities=entities or {})
        self.memory.conversation.append_turn(session_id, turn)
        if entities:
            for name, value in entities.items():
                self.memory.conversation.set_entity(session_id, name, value)
                self.memory.conversation.set_entity(session_id, f"last_{name}", value)

    def resolve_references(
        self,
        session_id: str,
        text: str,
        user_id: str | None = None,
    ) -> tuple[str, list[ResolvedReference]]:
        """
        Résout les références contextuelles dans le texte.
        Ex: « emmène-moi là-bas » → destination affichée à l'écran.
        """
        ctx = self.assemble(session_id, user_id)
        if ctx is None:
            return text, []

        resolved: list[ResolvedReference] = []
        enriched = text

        for pattern, ref_type in _REFERENCE_PATTERNS:
            if not pattern.search(text):
                continue

            value, source, confidence = self._resolve_ref(ctx, ref_type)
            if value is None:
                continue

            resolved.append(
                ResolvedReference(
                    phrase=pattern.pattern,
                    resolved_to=ref_type,
                    value=value,
                    source=source,
                    confidence=confidence,
                )
            )
            enriched = pattern.sub(self._format_substitution(ref_type, value), enriched)

        return enriched, resolved

    def _resolve_ref(
        self,
        ctx: TessContext,
        ref_type: str,
    ) -> tuple[Any | None, str, float]:
        if ref_type == "displayed_destination":
            dest = ctx.screen.displayed_destination
            if dest:
                return dest, "screen.displayed_destination", 0.95
            last_place = self.memory.conversation.get_last_assistant_entity(
                ctx.session_id, "place"
            )
            if last_place:
                return last_place, "conversation.last_place", 0.85
            return None, "", 0.0

        if ref_type == "current_position":
            if ctx.position.geo and ctx.position.geo.latitude is not None:
                return {
                    "lat": ctx.position.geo.latitude,
                    "lon": ctx.position.geo.longitude,
                }, "position.geo", 0.9
            return None, "", 0.0

        if ref_type in ("last_person", "last_person_contact"):
            person = ctx.screen.displayed_entity
            if person and person.get("type") == "person":
                return person, "screen.displayed_entity", 0.9
            person = self.memory.conversation.get_last_assistant_entity(
                ctx.session_id, "person"
            )
            if person:
                return person, "conversation.last_person", 0.85
            return None, "", 0.0

        return None, "", 0.0

    @staticmethod
    def _format_substitution(ref_type: str, value: Any) -> str:
        if ref_type == "displayed_destination":
            label = value.get("label") or value.get("name") or "destination"
            return f"[{label}]"
        if ref_type == "current_position":
            return "[position actuelle]"
        if ref_type in ("last_person", "last_person_contact"):
            name = value.get("name") or value.get("role") or "contact"
            return f"[{name}]"
        return "[référence résolue]"

    def bind_mission(self, session_id: str, mission_id: str, title: str, priority: str) -> None:
        ctx = self.get(session_id)
        if ctx is None:
            return
        ctx.mission = MissionContext(
            mission_id=mission_id,
            title=title,
            status="RUNNING",
            priority=MissionPriority(priority),
        )
        ctx.conversation.active_mission_id = mission_id

    @staticmethod
    def new_trace() -> dict[str, str]:
        rid = str(uuid.uuid4())
        return {"request_id": rid, "correlation_id": rid}
