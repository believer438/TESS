"""Script de validation locale — sans serveur."""

import asyncio
import sys
from pathlib import Path

# Make this script deterministic when invoked exactly as documented from the
# repository root; callers no longer need to remember PYTHONPATH=. .
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.base.agent import AgentHandleInput
from agents.bootstrap import bootstrap_core_emergency, list_core_emergency_agents


async def main() -> None:
    boot = bootstrap_core_emergency()
    agents = list_core_emergency_agents(boot)
    print(f"Agents enregistrés: {len(agents)}")
    print(f"Tools enregistrés: {len(boot.tool_registry.list())}")

    emergency = boot.agent_registry.get("emergency-agent")
    assert emergency is not None

    fire = await emergency.handle(
        AgentHandleInput(
            intent="Il y a un incendie dans une maison",
            context={"user_permissions": ["location:read", "emergency:*"]},
            mission_id="mis_fire_demo",
            correlation_id="corr_fire_demo",
        )
    )
    print(f"Fire workflow: {fire.output['workflow']} — {fire.status}")

    medical = await emergency.handle(
        AgentHandleInput(
            intent="Besoin ambulance, personne inconsciente",
            context={"user_permissions": ["location:read", "medical:*"]},
            mission_id="mis_med_demo",
            correlation_id="corr_med_demo",
        )
    )
    print(f"Medical workflow: {medical.output['workflow']} — {medical.status}")

    for agent in agents:
        print(f"  - {agent['id']} ({agent['domain']})")


if __name__ == "__main__":
    asyncio.run(main())
