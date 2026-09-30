# Agent Contract

Every agent exposes an id, version, domain, risk level, permissions, tools, allowed scope and explicit prohibitions. A domain agent can propose and execute only through registered tools. High and critical tools require permission and explicit confirmation; emergency escalation remains auditable and never silently authorizes unrelated actions.

The registry is the extension point. Adding an agent should not modify the orchestrator kernel: implement `BaseAgent`, provide a manifest/definition, register it at bootstrap, and add contract tests for permissions, failure modes and outputs.
