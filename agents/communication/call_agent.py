"""CallAgent — appels vocaux supervisés."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

call_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="call-agent",
        name="CallAgent",
        domain="communication",
        description="Préparation appels vocaux via Communication Service (PolicyEngine).",
        permissions=["communication:call"],
        tools=["make_call", "call_status", "schedule_call", "call_history"],
        scope=["communication", "voice"],
        risk_level="HIGH",
        keywords=[
            "appeler", "call", "téléphone", "appel", "vocaux",
            "composer", "rappeler", "conférence",
        ],
        accept_message=(
            "CallAgent prépare une demande d'appel "
            "(Phase 0 — aucune confirmation d'appel passé)."
        ),
    )
)
