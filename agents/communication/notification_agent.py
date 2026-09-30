"""NotificationAgent — push, email et alertes."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

notification_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="notification-agent",
        name="NotificationAgent",
        domain="communication",
        description="Notifications push, email et alertes in-app.",
        permissions=["communication:notify"],
        tools=[
            "push_notification",
            "send_email",
            "notification_preferences",
            "notification_status",
        ],
        scope=["communication", "notifications"],
        risk_level="MEDIUM",
        keywords=[
            "notification", "alerte", "push", "email", "rappel",
            "notifier", "avertissement", "informer",
        ],
        accept_message=(
            "NotificationAgent prépare une notification "
            "(Phase 0 — sans envoi réel sans confirmation)."
        ),
    )
)
