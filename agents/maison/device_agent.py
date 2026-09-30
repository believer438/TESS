"""DeviceAgent — registre des appareils (Device Registry)."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

device_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="device-agent",
        name="DeviceAgent",
        domain="maison",
        description="Registre des appareils : inventaire, métadonnées et permissions.",
        permissions=["device:read", "device:register"],
        tools=[
            "device_registry_lookup",
            "register_device",
            "device_metadata",
            "device_permissions",
        ],
        scope=["maison", "device_registry"],
        risk_level="MEDIUM",
        keywords=[
            "appareil", "device", "registre", "registry", "inventaire",
            "équipement", "périphérique", "enregistrer appareil",
        ],
        accept_message=(
            "DeviceAgent consulte ou met à jour le registre d'appareils "
            "(Phase 0 — sans commande directe sur appareil)."
        ),
    )
)
