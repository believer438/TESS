"""Mini-orchestrateur domaine Ville."""

from agents.base.mini_orchestrator import MiniOrchestrator
from agents.ville.traffic_agent import traffic_agent
from agents.ville.mobility_agent import mobility_agent
from agents.ville.mapping_agent import mapping_agent
from agents.ville.local_knowledge_agent import local_knowledge_agent
from agents.ville.infrastructure_agent import infrastructure_agent
from agents.ville.weather_agent import weather_agent

ville_orchestrator = MiniOrchestrator(
    _id="ville-orchestrator",
    _name="VilleOrchestrator",
    _domain="ville",
    _description=(
        "Coordonne TrafficAgent, MobilityAgent, MappingAgent, "
        "LocalKnowledgeAgent, InfrastructureAgent et WeatherAgent."
    ),
    _sub_agents=[
        traffic_agent,
        mobility_agent,
        mapping_agent,
        local_knowledge_agent,
        infrastructure_agent,
        weather_agent,
    ],
    _permissions=[
        "ville:read",
        "ville:coordinate",
        "traffic:read",
        "mapping:read",
        "weather:read",
    ],
    _scope=["ville", "urban_intelligence"],
    _keywords=[
        "ville", "urbain", "goma", "trafic", "carte", "météo",
        "transport", "infrastructure", "quartier",
    ],
    _risk_level="MEDIUM",
)
