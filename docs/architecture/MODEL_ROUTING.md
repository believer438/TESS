# Model Routing

`AIGateway` is the only model entry point. Provider selection is configuration-driven and fails closed to the local heuristic provider when a cloud credential is absent. OpenAI, Azure OpenAI and Anthropic adapters are prepared but their keys are never required for local startup.

Model outputs are untrusted proposals. Policy, permission and application validation decide whether an action is allowed. Prompt versions, provider names and fallback state belong in lineage/audit metadata.
