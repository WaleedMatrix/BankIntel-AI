# ADR 0027 — Local live workspace boundary

## Context

Task 602 needs browser access to the existing governed evidence, calculation and human-review services. LangGraph checkpoints and workflow ownership are held in a single process. The recorded portfolio must stay independently runnable.

## Decision

Add an opt-in versioned FastAPI router. Authenticate two local account capabilities and derive scope from an operator-owned synthetic profile. Use an exact-origin write check and scoped HttpOnly sessions. A bounded worker runs the existing orchestration through the fixed stdio MCP launcher. Next.js uses a loopback rewrite only in the live configuration. Recorded and live builds use explicit provider selection.

## Alternatives and consequences

Direct browser access to MCP would expose the internal transport and operator-owned launch context. An external queue or identity service would add deployment and checkpoint semantics outside the controlled local scope. The local design bounds execution and preserves authority, with process restart clearing sessions and pending checkpoints. [Architecture](../architecture/28-full-stack-integration.md)
