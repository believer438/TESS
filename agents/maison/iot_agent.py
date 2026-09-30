"""IoTAgent — réseau IoT et protocoles."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

iot_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="iot-agent",
        name="IoTAgent",
        domain="maison",
        description="Réseau IoT, protocoles, hubs et connectivité des capteurs.",
        permissions=["iot:read", "iot:configure"],
        tools=[
            "scan_iot_network",
            "device_connectivity",
            "iot_protocol_info",
            "sensor_readings",
        ],
        scope=["maison", "iot"],
        risk_level="MEDIUM",
        keywords=[
            "iot", "capteur", "sensor", "hub", "zigbee", "z-wave",
            "wifi", "connecté", "smart home", "mqtt",
        ],
        accept_message=(
            "IoTAgent interroge l'état du réseau IoT via les tools autorisés."
        ),
    )
)
