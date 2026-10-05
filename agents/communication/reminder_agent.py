"""ReminderAgent — crée des rappels via le service TESS, sans effet externe implicite."""

from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.tasks.reminders import ReminderService


LOCAL_ZONE = ZoneInfo("Africa/Lubumbashi")


class ReminderAgent(BaseAgent):
    def __init__(self, event_bus=None) -> None:
        super().__init__(event_bus)
        self._service: ReminderService | None = None

    @property
    def definition(self) -> AgentDefinition:
        return AgentDefinition(
            id="reminder-agent",
            name="ReminderAgent",
            domain="reminders",
            description="Crée, consulte et termine les rappels utilisateur via ReminderService.",
            permissions=["reminders:read", "reminders:create", "reminders:manage"],
            tools=["reminder.create", "reminder.list", "reminder.complete", "reminder.cancel"],
            scope=["reminders", "follow_up"],
            can=["créer un rappel avec une échéance explicite", "retourner l’état réel d’un rappel"],
            cannot=["envoyer un SMS, email ou appel sans provider et confirmation", "modifier le code ou les permissions"],
            priority_handling=["P0", "P1", "P2", "P3", "P4"],
            risk_level="LOW",
            keywords=["rappelle-moi", "rappel", "souviens-moi", "souviens-toi", "échéance", "reminder"],
        )

    def bind_reminder_service(self, service: ReminderService) -> None:
        self._service = service

    async def health(self) -> dict[str, str]:
        return {"status": "healthy" if self._service else "degraded", "details": "ReminderService lié" if self._service else "ReminderService non lié"}

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        if self._service is None:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Le service de rappels n’est pas initialisé.",
                output={"provider_state": "UNAVAILABLE", "requires_user_input": False},
            )

        capability = str(input.context.get("capability", "process_intent"))
        user_id = str(input.context.get("user_id", ""))
        if not user_id:
            return AgentHandleResult(agent_id=self.definition.id, status="REJECTED", message="Utilisateur requis.", output={"provider_state": "UNAVAILABLE"})

        if capability in {"list_reminders", "reminder.list"}:
            reminders = await self._service.list_for_user(user_id)
            return AgentHandleResult(agent_id=self.definition.id, status="ACCEPTED", message=f"{len(reminders)} rappel(s) récupéré(s).", output={"reminders": [item.model_dump(mode="json") for item in reminders], "provider_state": "LOCAL_SERVICE"})

        due_at = self._parse_due_at(input.context.get("due_at"), input.intent)
        if due_at is None:
            return AgentHandleResult(agent_id=self.definition.id, status="REJECTED", message="J’ai besoin d’une échéance précise, par exemple « dans 30 minutes » ou « demain à 09:00 ».", output={"requires_user_input": True, "next_question": "À quel moment dois-je te rappeler ?", "provider_state": "LOCAL_SERVICE"})

        message = str(input.context.get("reminder_message") or self._clean_message(input.intent))
        reminder = await self._service.create(
            user_id=user_id,
            message=message,
            due_at=due_at,
            channel=str(input.context.get("channel", "in_app")),
            mission_id=input.mission_id,
            metadata={"created_by": self.definition.id, "correlation_id": input.correlation_id},
        )
        await self.emit("REMINDER_CREATED", input.correlation_id, {"reminder": reminder.model_dump(mode="json")})
        return AgentHandleResult(agent_id=self.definition.id, status="ACCEPTED", message=f"Rappel créé pour le {reminder.due_at.astimezone(LOCAL_ZONE).strftime('%d/%m/%Y à %H:%M')}.", output={"reminder": reminder.model_dump(mode="json"), "provider_state": "LOCAL_SERVICE"})

    @staticmethod
    def _clean_message(text: str) -> str:
        return ReminderAgent._clean_message_robust(text)

    @staticmethod
    def _clean_message_robust(text: str) -> str:
        # The boundary is important: without it, "demain" was interpreted as
        # the optional word "de" and was truncated to "main".
        cleaned = re.sub(r"^\s*(rappelle[- ]moi|souviens[- ]toi|souviens[- ]moi|remind me)(?:\s+de(?=\s)|\s+to(?=\s))?\s*", "", text, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s+dans\s+\d+\s+(?:minute|minutes|heure|heures|jour|jours)\s*$", "", cleaned, flags=re.IGNORECASE)
        # [^\x00-\x7f] also tolerates the accented "a" when a client
        # normalizes the request with a legacy encoding.
        clock_word = r"(?:[^\x00-\x7f]|a)"
        clock = r"\d{1,2}(?:(?:[:h])\d{1,2}|h)?"
        cleaned = re.sub(r"^\s*demain(?:\s+" + clock_word + r"\s*" + clock + r")?\s*(?:de\s+|pour\s+)?", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s+" + clock_word + r"\s*" + clock + r"\s*(?:de\s+|pour\s+)?", " ", cleaned, count=1, flags=re.IGNORECASE)
        return cleaned.strip(" .,:;?!") or "Rappel TESS"

    @staticmethod
    def _legacy_clean_message(text: str) -> str:
        cleaned = re.sub(r"^\s*(rappelle[- ]moi|souviens[- ]toi|souviens[- ]moi|remind me)(?:\s+de|\s+to)?\s*", "", text, flags=re.IGNORECASE)
        # Support the two natural French forms without losing the actual
        # reminder content:
        #   "rappelle-moi de vérifier le dossier dans 10 minutes"
        #   "rappelle-moi demain à 10h de tester TESS"
        cleaned = re.sub(
            r"\s+dans\s+\d+\s+(?:minute|minutes|heure|heures|jour|jours)\s*$",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            r"^\s*demain(?:\s+(?:à|a)\s*\d{1,2}(?:[:h]\d{1,2})?)?\s*(?:de\s+|pour\s+)?",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            r"\s+(?:à|a)\s*\d{1,2}(?:[:h]\d{1,2})?\s*(?:de\s+|pour\s+)?",
            " ",
            cleaned,
            count=1,
            flags=re.IGNORECASE,
        )
        return cleaned.strip(" .,:;?!") or "Rappel TESS"

    @staticmethod
    def _parse_due_at(value: object, text: str) -> datetime | None:
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=LOCAL_ZONE)
            except ValueError:
                pass
        source = text.lower()
        now = datetime.now(LOCAL_ZONE)
        relative = re.search(r"dans\s+(\d+)\s+(minute|minutes|heure|heures|jour|jours)", source)
        if relative:
            amount = int(relative.group(1)); unit = relative.group(2)
            delta = timedelta(minutes=amount) if unit.startswith("minute") else timedelta(hours=amount) if unit.startswith("heure") else timedelta(days=amount)
            return now + delta
        clock = re.search(r"(?:demain|à|a)\s*(?:à|a)?\s*(\d{1,2})(?:[:h](\d{1,2}))?", source)
        if "demain" in source and clock:
            target = now.date() + timedelta(days=1)
            return datetime.combine(target, time(int(clock.group(1)), int(clock.group(2) or 0), tzinfo=LOCAL_ZONE))
        if clock and any(token in source for token in ("à", " a ")):
            candidate = datetime.combine(now.date(), time(int(clock.group(1)), int(clock.group(2) or 0), tzinfo=LOCAL_ZONE))
            return candidate if candidate > now else candidate + timedelta(days=1)
        if "demain" in source:
            return datetime.combine(now.date() + timedelta(days=1), time(9, 0, tzinfo=LOCAL_ZONE))
        return None


reminder_agent = ReminderAgent()

__all__ = ["ReminderAgent", "reminder_agent"]
