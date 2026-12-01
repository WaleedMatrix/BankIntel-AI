# Local banking MCP server

Task 501 serves eight read-only tools through the official Python MCP SDK 2.3.0. The standard stdio transport supports current MCP clients and the legacy initialization handshake. The SDK is MIT licensed and supports Python 3.11. The application HTTP server keeps its existing routes. [SDK release](https://pypi.org/project/mcp/2.3.0/)

## Authority and composition

One OS-launched process belongs to one trusted local client and one operator-owned profile. The profile selects exact document versions, extraction runs, lexical generations, and governed synthetic banking objects. The operator controls PostgreSQL settings, the artifact root, and any provisioned generation model. The profile and these paths are outside the tool schemas. The server derives all access from this profile and the existing record-level access and eligibility checks.

Retrieval uses the existing lexical service and reverifies returned evidence. Physical page access checks the exact granted version and run, applies extraction eligibility, rechecks the immutable artifact and exposes only original blocks and eligible tables from that page. Evidence outside synthetic provenance is excluded in this controlled deployment. Financial and compliance tools delegate to Task 404. The operator profile accepts the governed synthetic requirement contract with fixture evidence. Document-backed regulatory comparisons remain outside this profile format. Financial evidence eligibility and typed calculation provenance are enforced by the existing domain services.

The answer tool uses the existing grounded-generation service over lexical candidates when the verified local Qwen bundle is explicitly configured. Results retain the service's abstention outcomes and authoritative citations. The process returns `model_unavailable` when started without that optional bundle. Model selection, deployment settings and prompts are server-owned. The report tool produces an immutable draft with the underlying source classification and mandatory human review.

## Tool contract

| Name | Input | Structured result |
| --- | --- | --- |
| `search_evidence` | `query`, optional `limit` from 1 to 10 | Scoped ranked evidence and diagnostics |
| `get_document_page` | `version_id`, `run_id`, `page_number` | Original blocks, physical page metadata and source scope |
| `answer_banking_question` | `question` | Verified claims and citations or grounded abstention |
| `compare_policy_requirements` | `obligation_id`, `policy_id`, `as_of`, optional `category` and `product` | Written-policy comparison |
| `assess_compliance_gaps` | Same comparison selectors without `policy_id` | Assessment against the authorized inventory |
| `calculate_financial_ratios` | `selection_id`, optional shared `include_deterioration` flag | Eight Task 402 calculation results |
| `assess_financial_risk` | `selection_id`, optional `include_deterioration` | Synthetic indicators and supporting calculations |
| `create_analytical_report` | `analysis` with `kind` of `compliance` or `financial` and that request's selectors | Review-required draft with evidence and rule identities |

`tools/list` publishes exact JSON schemas. Each success carries an execution ID, review state and typed result. Rejected calls use MCP's tool-error flag and a safe code. Unavailable and unauthorized selectors share `evidence_unavailable`. A valid search with no hits or a grounded abstention retains the domain status in its structured result.

Execution is serialized. The application bounds parsed arguments at 12 KiB and a complete logical result at 96 KiB before release. Oversized outputs return `output_limit` without clipping evidence. The request deadline includes time waiting for the execution slot. It is ten seconds for document and banking operations and 55 seconds for grounded generation. Timeouts apply to asynchronous calls within the bounded profile. The local client must be trusted with process launch and transport access.

## Tracing and handoff

Stderr carries one JSON completion record per dispatched tool call with execution ID, callable name, UTC start and completion times, duration, status, safe failure code and review state. Inputs, operands, output excerpts, and internal exception detail are omitted. The operator can correlate a client result to its trace record through the execution ID. The runtime uses the existing settings, async engine and session factory, and closes the engine and optional model when stdio ends.

Task 502 can connect through an official MCP client, discover these schemas, pass selectors from trusted workflow state, and propagate the returned review state. Client-side data handling must honor the underlying evidence classification. The server treats tool annotations as descriptive metadata. [Local runbook](../runbooks/mcp-local-development.md) · [Validation](../../reports/mcp-integration-validation.md)
