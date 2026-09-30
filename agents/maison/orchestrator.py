"""Mini-orchestrateur domaine Maison."""

from agents.base.mini_orchestrator import MiniOrchestrator
from agents.maison.home_agent import home_agent
from agents.maison.iot_agent import iot_agent
from agents.maison.device_agent import device_agent

maison_orchestrator = MiniOrchestrator(
    _id="maison-orchestrator",
    _name="MaisonOrchestrator",
    _domain="maison",
    _description="Coordonne HomeAgent, IoTAgent et DeviceAgent.",
    _sub_agents=[home_agent, iot_agent, device_agent],
    _permissions=["maison:read", "maison:coordinate", "home:read", "device:read"],
    _scope=["maison", "home", "iot"],
    _keywords=[
        "maison", "domotique", "iot", "appareil", "device",
        "smart home", "connecté",
    ],
    _risk_level="MEDIUM",
)
