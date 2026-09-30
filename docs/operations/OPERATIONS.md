# Operations

Check `/health`, `/api/v1/health/system`, agent health and monitoring routes. Correlate requests with `X-Request-Id` and `X-Correlation-Id`. Failed workers retry through `TaskRuntime`; durable queue deployment should use Redis or a managed queue with a dead-letter queue. Never put access tokens, provider payloads or raw secrets in logs.
