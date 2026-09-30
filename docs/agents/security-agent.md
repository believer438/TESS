# Security Agent

## Responsibility

`security-agent` is the deterministic gate before sensitive execution. It evaluates untrusted text, actor identity, tenant boundary, permissions, risk, policy and confirmation. It does not grant permanent permissions and it never calls an external integration directly.

## Input contract

The handler accepts `domain`, `action`, `user_id`, `actor_user_id`, `tenant_id`, `resource_tenant_id`, `user_role`, `authorized_roles`, `user_permissions`, `required_permissions`, optional `tool_id`, `raw_text`, `emergency_level` and `confirmation_present` in `AgentHandleInput.context`.

## Output contract

The output contains a decision id, `allowed`, risk level, confirmation state, human escalation state, reason, applied checks, policy decision, actor scope, mission id and UTC evaluation timestamp. A rejection is explicit and does not execute the requested action.

## Failure modes covered

- prompt-policy override or malformed input: reject;
- tenant mismatch: reject;
- missing permission: reject;
- actor mismatch or missing identity: reject;
- unauthorized role: reject through `PolicyEngine`;
- high/critical action without confirmation: reject;
- critical emergency: mark for human escalation and audit.

## Validation

Dedicated tests cover scoped low-risk approval, prompt injection plus cross-tenant denial, and confirmation enforcement for financial actions. Full suite result after this agent: 99 passed, 1 warning.
