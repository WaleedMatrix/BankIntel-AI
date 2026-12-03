# Full-stack integration

Task 602 adds an opt-in live workspace to the existing local FastAPI process. The six Next.js views consume a scoped workspace projection. The recorded build keeps the Task 601 fixtures and review simulation. Only a build configured with a loopback API port rewrites the live API paths. Live failures stay visible in live mode.

## HTTP contracts

The following paths are under `/api/v1/live`. FastAPI publishes the request and evidence schemas in its local OpenAPI document. [Backend routes](../../src/bankintel/api/live_routes.py) · [Browser adapter](../../apps/web/lib/live.ts)

| Method and path | Contract |
| --- | --- |
| `POST /session` | Operator credentials for the selected local account. Sets a one-hour opaque HttpOnly session cookie. |
| `GET /session` and `DELETE /session` | Server-confirmed account capability and local sign-out |
| `GET /workspace` | Scoped, current catalog, synthetic statement and ratio projections, written-policy findings, reports and visible runs |
| `GET /documents/{version_id}/{run_id}/pages/{page_number}` | Exact admitted synthetic physical page, original blocks and approved structured tables |
| `POST /workflows` | Mode, objective, client-generated idempotency UUID and optional customer/scenario selectors. Returns 202 and a run ID. |
| `GET /workflows/{id}` | Current run stage, verified answer or abstention, safe trace, report and available review state |
| `POST /workflows/{id}/review` | Exact challenge, decision and a reason for rejection. Response reports the backend-confirmed outcome. |

Customer and compliance views reuse the existing deterministic services. Backend display projections serialize financial decimals as strings. Chart coordinates convert those strings to numbers for plotting, and exact values remain available in tables and operand drawers. Document previews reuse scoped `BankingTools.page`. The operator inventory grants exact versions and extraction runs. Public inventory entries can be withheld with metadata. Live research uses the established Task 501 lexical candidate strategy and existing grounded verifier.

## Local authority

Each local account authenticates against a distinct operator-configured credential. The analyst sees their own runs. The reviewer receives explicit inspection and review authority within the same operator-selected synthetic workspace. The server derives the principal and capability for every operation. Browser requests use opaque, short-lived HttpOnly, SameSite Strict cookies. Writes require the configured loopback browser Origin. The API supplies no cross-origin grants. Port selection and trusted profile paths are server configuration. Requests cannot provide tool names, roles, model paths or access grants.

Use one loopback API process. The worker serializes execution and retains an active run, up to three queued requests and up to sixteen total runs per process. The graph retains the existing tool limit, deadline and allowlist. The frontend polls real events and stage changes. The review service verifies the digest, checkpoint and interrupt before recording a receipt and resuming the graph. A process restart clears sessions, runs and review challenges. The UI reports an unavailable run and directs the analyst to start a new one.

## Task 701 handoff

The recorded workstation can run on a standalone Next.js host without PostgreSQL, Python, model files, or the live rewrite. Public demo source content remains limited to approved synthetic exports and recorded inventory metadata. Live deployment would require a production authentication boundary, TLS, approved artifact storage and a reviewed session and checkpoint architecture. The current live runner targets controlled synthetic use on loopback. [Launch](../runbooks/local-full-stack-development.md) · [Validation](../../reports/full-stack-integration-validation.md)
