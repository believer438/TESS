"""Validation locale du registre métier canonique — sans serveur."""

import asyncio
import sys
from pathlib import Path

# Make this script deterministic when invoked exactly as documented from the
# repository root; callers no longer need to remember PYTHONPATH=. .
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bootstrap import EXPECTED_AGENT_COUNT, bootstrap_platform


async def main() -> None:
    platform = await bootstrap_platform(connect_db=False)
    definitions = platform.agent_registry.list_definitions()
    assert len(definitions) == EXPECTED_AGENT_COUNT == 4
    expected = {"support-agent", "city-agent", "market-agent", "bank-agent"}
    assert {definition.id for definition in definitions} == expected
    print(f"Agents métier enregistrés: {len(definitions)}")
    print(f"Tools enregistrés: {platform.tess.tool_count()}")
    for definition in definitions:
        print(f"  - {definition.id} ({definition.domain})")


if __name__ == "__main__":
    asyncio.run(main())
