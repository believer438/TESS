# Security Controls

Defaults are fail-closed: authentication is required, CORS is explicit, rate limiting is enabled, high-risk tools require confirmation, and agents cannot call connectors directly.

Input safety rejects prompt-policy override patterns, strips NUL bytes and bounds message size. Outbound URL validation rejects non-HTTP(S), credentials, loopback, private and link-local addresses. Audit/log payloads redact likely tokens. Memory and RAG namespaces are mandatory and tenant scoped. Tool execution checks agent membership, permissions and confirmation before calling a connector.

Production still requires threat modelling, secret rotation, dependency scanning, network egress policy, database row-level security and external penetration testing.
