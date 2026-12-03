# ADR 0028 ? Recorded-only public export

## Status

Accepted for the Task 701 release candidate. Hosted promotion remains pending.

## Context

The portfolio needs an anonymous walkthrough of six recorded views. The existing private workstation connects a Next.js server to a loopback-only FastAPI service that owns authorization, model execution and human review. Public hosting needs a boundary that excludes that runtime.

## Decision

Build the public demo as a Next.js static export using the existing recorded fixtures. Vercel builds require an explicit public build flag. The build rejects live proxy configuration in public mode. Publish the static output only, with ordinary page links to its exported directory routes. The private build continues using Next.js client navigation and its configured loopback proxy.

## Alternatives considered

A hosted application server with a runtime demo flag would retain a sensitive execution surface and rely on deployment configuration to keep it disabled. A second frontend would duplicate the workspace and its usability tests.

## Consequences

Public workflow activity is replayed from approved recorded data. Demo review is browser-local. Static navigation can trigger full-page loads. Live analysis and durable evidence continue to require the separately configured private environment. The deployed artifact and Git SHA must pass the owner verification in the [Vercel runbook](../runbooks/public-demo-deployment.md).
