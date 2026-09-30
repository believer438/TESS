"""MessagingAgent — SMS et messagerie."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

messaging_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="messaging-agent",
        name="MessagingAgent",
        domain="communication",
        description="SMS, chat in-app et messagerie multicanal.",
        permissions=["communication:send"],
        tools=["send_sms", "send_message", "message_status", "conversation_history"],
        scope=["communication", "messaging"],
        risk_level="HIGH",
        keywords=[
            "sms", "message", "messagerie", "chat", "whatsapp",
            "envoyer message", "texto", "conversation",
        ],
        accept_message=(
            "MessagingAgent prépare un envoi de message "
            "(Phase 0 — consentement et PolicyEngine requis)."
        ),
    )
)
