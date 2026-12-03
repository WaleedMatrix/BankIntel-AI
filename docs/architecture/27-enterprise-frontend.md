# Enterprise intelligence frontend

Task 601 adds a local BankIntel AI workstation in [apps/web](../../apps/web). Analysts can follow a recorded answer from its citation to its source, inspect deterministic calculations, compare written requirements, and see where an analytical workflow pauses for review.

## Routes and components

| Route | Analyst workflow |
| --- | --- |
| `/` | Start an analysis, compare two reported balance sheets, and open a recorded finding or checkpoint |
| `/copilot` | Choose a supported analysis mode, send a recorded example, inspect its evidence, or see an abstention |
| `/documents` | Filter and sort source inventory, inspect selected versions and eligible physical-page evidence |
| `/compliance` | Select a synthetic comparison, examine written terms and field findings, then open the review report |
| `/financial-risk` | Find a fictional customer, compare statements, inspect ratio inputs and synthetic risk-rule outcomes |
| `/agents` | Select and replay a captured workflow, examine safe MCP trace metadata, and try the review controls |

Next.js App Router serves the layout and route entry points. Client components own filters, dialog state, chart interaction, conversation state and trace playback. Financial and comparison selections use query parameters, and catalog and workflow deep links open their selected records. Copilot history and demo review decisions live in component state. The theme choice is stored on the device.

## Design system

A navy navigation rail, teal selection states and a light analytical canvas identify the workspace. Dark mode has separate semantic surface and text tokens. Geist Sans supplies interface typography and Geist Mono marks execution metadata. Layout uses a shared rhythm, readable table density and progressively disclosed technical details. Chart inputs contain the fixture's two periods. Tooltips and the adjacent value table read original Decimal strings, and plot coordinates use JavaScript numbers.

Landmarks, native dialogs, labeled inputs, semantic tables, persistent focus indicators, text statuses and reduced-motion CSS support keyboard and assistive navigation. The mobile drawer preserves the six destinations. Wide tables scroll within their panels. Browser validation and screenshots are linked in the [validation report](../../reports/frontend-validation.md).

The lockfile pins Next.js 16.5.0, React 19.3.1, Tailwind CSS 4.3.5, TypeScript 5.9.3, Lucide 1.86.0, Recharts 3.11.3, Geist 1.9.2 and Playwright 1.65.2.

## Recorded data and provider contract

[Display contracts](../../apps/web/lib/contracts.ts) define synthetic customer projections, policy comparison findings, document references, workflow events and the discriminated Copilot result. [IntelligenceProvider](../../apps/web/lib/provider.ts) exposes a fixed dataset and asynchronous request resolution. The recorded adapter resolves fixed demonstration questions, with a bounded customer identifier form for financial analysis. Other requests produce an explicit abstention. The underlying MCP, generation and authorization operations belong to the captured backend run.

[The exporter](../../scripts/export_frontend_demo.py) calls the existing scoped risk, comparison, report and evidence eligibility functions on designated synthetic corpora. The browser receives exact decimal strings, source and version identities, recorded classification and display-safe limitations. The Phase 3 evidence fixtures pass the same eligibility preparation before excerpt or table export. One existing SBP catalog entry supplies public inventory fields only.

[Workflow recording](../../scripts/record_frontend_workflows.py) captures projections of the two designated Task 502 tests. The research and integrated test runs against disposable PostgreSQL and the authorized Qwen bundle. A public synthetic claim carries the verified physical page and block identity. The fixture selector excludes the inaccessible sentinel. The generated JSON is browser-readable, including fictional records labeled Internal. That label identifies governed fixture classifications in the original analysis. Every record in the packaged snapshot is intended for local demonstration.

## Task 602 handoff

Map a separate live adapter to trusted service results and expose its actual disconnected, failure, abstention and review states. Connect identity and permitted scope through a server-owned boundary. Preserve the selected document version, extraction run, page, source span or cell, and citation integrity when mapping results. Keep financial values and arithmetic in the deterministic Python services. Distinguish data classification, authorization and extraction eligibility throughout the read and citation flows. Scope inventory and searches on the server.

Use the Task 502 typed request, summary, trace, draft and outcome interfaces for live workflows. Bind reviewer identity and role server-side, and submit the original challenge, version and digest through the existing review service. Report stale or unavailable checkpoints explicitly. The current service retains checkpoints in the originating process. [Banking services](24-banking-intelligence-services.md) · [MCP contracts](25-mcp-server.md) · [Workflow and review contracts](26-multi-agent-orchestration.md)
