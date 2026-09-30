# Reasoning Agent

`reasoning-agent` analyses a bounded user request, extracts entities and urgency signals, and delegates policy/execution decisions to the orchestrator and Security Agent. It never calls an external tool and never changes permissions.

The model adapter is provider-neutral and falls back to the local heuristic provider. Outputs expose conclusion, evidence references, confidence and uncertainty, not private chain-of-thought. Context fields named `secrets`, `credentials` or `tokens` are excluded before model routing.
