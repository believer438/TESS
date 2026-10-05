"""Mini-orchestrateur domaine Communication."""

from agents.base.mini_orchestrator import MiniOrchestrator
from agents.communication.call_agent import call_agent
from agents.communication.messaging_agent import messaging_agent
from agents.communication.translation_agent import translation_agent
from agents.communication.notification_agent import notification_agent
from agents.communication.reminder_agent import reminder_agent
from agents.communication.follow_up_agent import follow_up_agent

communication_orchestrator = MiniOrchestrator(
    _id="communication-orchestrator",
    _name="CommunicationOrchestrator",
    _domain="communication",
    _description=(
        "Coordonne CallAgent, MessagingAgent, TranslationAgent "
        "et NotificationAgent."
    ),
    _sub_agents=[call_agent, messaging_agent, translation_agent, notification_agent, reminder_agent, follow_up_agent],
    _permissions=["communication:read", "communication:coordinate", "communication:send"],
    _scope=["communication"],
    _keywords=[
        "communication", "appeler", "message", "notification",
        "traduire", "sms", "email", "contacter",
    ],
    _risk_level="HIGH",
)
