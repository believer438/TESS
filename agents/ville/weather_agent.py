"""WeatherAgent — météo locale."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

weather_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="weather-agent",
        name="WeatherAgent",
        domain="ville",
        description="Météo actuelle, prévisions et alertes pour la zone urbaine.",
        permissions=["weather:read"],
        tools=["weather_current", "weather_forecast", "weather_alert"],
        scope=["ville", "weather"],
        risk_level="LOW",
        keywords=[
            "météo", "weather", "pluie", "température", "alerte météo",
            "prévision", "orage", "vent", "humidité",
        ],
        accept_message=(
            "WeatherAgent prépare une consultation météo via les tools autorisés."
        ),
    )
)
