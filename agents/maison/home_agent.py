"""HomeAgent — domotique et scénarios maison."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

home_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="home-agent",
        name="HomeAgent",
        domain="maison",
        description="Domotique, scénarios, automatisation et état du foyer.",
        permissions=["home:read", "home:control"],
        tools=["list_devices", "control_device", "create_scene", "home_status"],
        scope=["maison", "home", "domotique"],
        risk_level="MEDIUM",
        keywords=[
            "maison", "home", "domotique", "scène", "automatisation",
            "lumière", "porte", "thermostat", "alarme",
        ],
        accept_message=(
            "HomeAgent prépare une action domotique "
            "(Phase 0 — confirmation requise pour toute commande)."
        ),
    )
)
