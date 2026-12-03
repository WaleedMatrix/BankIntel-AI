# ADR 0026 — Recorded enterprise workstation boundary

## Context

Task 601 requires a functional local demonstration prior to Task 602 live integration. Existing evidence, financial results and analytical workflow traces carry provenance, classification and review status.

## Decision

Build a separate Next.js application with a typed recorded provider. Export designated synthetic fixtures through the governed calculation and evidence services and capture the Task 502 demonstrations from real MCP calls. Project only fields required by the interface. Keep the snapshot public-safe and represent withheld public inventory with metadata. Demo review decisions run locally against the displayed recording.

## Alternatives considered

- Direct browser access to MCP or FastAPI would require live transport, authentication and reviewer integration within Task 601.
- Hand-authored sample responses would detach financial values and workflow events from the services that produced them.

## Consequences

The UI can be built and inspected without Python, PostgreSQL or inference once the snapshot exists. Regenerating the recording requires the designated test environment and existing model. Any live adapter must preserve authoritative identity, scope and review semantics through a trusted server boundary. [Enterprise frontend architecture](../architecture/27-enterprise-frontend.md)
