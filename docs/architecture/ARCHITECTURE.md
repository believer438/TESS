# TESS Core Architecture

TESS is a modular monolith with one FastAPI gateway, a deterministic local provider for development, PostgreSQL/Supabase as the durable store, Redis as an optional cache/queue, and isolated workers for retryable work.

The hard boundary is `agent -> tool -> integration -> external API`. Agents never receive database sessions or provider secrets. The orchestrator owns intent classification, planning, policy evaluation, permission checks, execution, supervision and audit correlation. Workflow execution validates DAGs, runs independent levels concurrently, retries transient failures with bounded exponential backoff, supports cooperative cancellation, records attempts and deduplicates replays through an idempotency key.

Runtime modules:

- `core/intelligence`: LLM, embedding, STT and TTS ports plus providers.
- `core/orchestrator`: routing, workflow execution, policy and supervisor bridge.
- `core/registry`: versioned agent and tool capabilities.
- `core/memory` and `core/knowledge`: scoped memory and provenance-aware RAG.
- `core/tasks`, `workers`: idempotent execution and retry boundaries.
- `core/database`, `migrations`: PostgreSQL/Supabase schemas.

Frontend applications are outside this backend scope.
