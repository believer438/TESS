"""EdgeAgent — TESS Edge, offline-first et gateways locaux (Phase 0 stub)."""

from agents.base.factory import CreateAgentStubOptions, create_agent_stub

edge_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="edge-agent",
        name="EdgeAgent",
        domain="edge",
        description=(
            "Coordination TESS Edge : sync offline, gateways locaux, "
            "exécution dégradée sans dépendance cloud totale."
        ),
        permissions=["edge:read", "edge:sync", "edge:local_execute"],
        tools=[
            "offline_queue",
            "sync_engine",
            "local_gateway",
            "conflict_resolution",
        ],
        scope=["edge", "mobile", "sync", "offline"],
        risk_level="MEDIUM",
        keywords=[
            "edge", "offline", "sync", "local", "hors ligne",
            "gateway", "dégradé", "synchronisation", "cache",
        ],
        can=[
            "gérer la file d'attente offline et la resynchronisation",
            "exécuter des capacités locales autorisées sans cloud",
            "résoudre les conflits selon la politique par type de donnée",
        ],
        accept_message=(
            "EdgeAgent prépare une opération locale/sync "
            "(Phase 0 — aucune sync distante confirmée)."
        ),
    )
)
