[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
# BankIntel AI

**An evidence-backed banking intelligence workstation for exploring documents, deterministic financial analysis, and human-reviewed AI workflows.**

![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB) ![Next.js](https://img.shields.io/badge/Next.js-App_Router-16243A) ![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-336791) ![MCP and LangGraph](https://img.shields.io/badge/MCP-LangGraph-11796F)

![BankIntel AI intelligence overview with synthetic balance sheets and a human review checkpoint](reports/release-screenshots/01-overview.png)

[Try the recorded journey](docs/portfolio-demonstration.md) · [Run the live application privately](docs/runbooks/local-full-stack-development.md) · [Release evidence](reports/phase-07-release-validation.md)

## Explore the workstation

- **AI Copilot and documents** surface verified claims alongside exact source versions, physical pages, excerpts and extraction limitations.
- **Financial risk** shows two reporting periods for fictional customers, eight deterministic ratios, attributed operands and synthetic risk indicators.
- **Compliance** compares written requirements and calls out differences, missing evidence and findings that require review.
- **Agent operations** shows live or captured supervisor and specialist events, actual MCP calls, draft fingerprints and human review checkpoints.

| Experience | What runs | Access |
| --- | --- | --- |
| Recorded portfolio | Six static screens, 30 fictional customers, 24 policy comparisons and four captured workflows | Browser-local demo review. The public deployment address is pending owner setup and verification. |
| Private live | Next.js, FastAPI, PostgreSQL with pgvector, verified local Qwen, stdio MCP and LangGraph | Local analyst and reviewer accounts with an operator-owned synthetic scope |

[Verified live citation](reports/release-screenshots/10-live-copilot.png) · [Financial calculation](reports/release-screenshots/05-financial-risk.png) · [Live reviewed report](reports/release-screenshots/11-live-reviewed.png)

## Architecture

```mermaid
flowchart LR
    U[Analyst or reviewer] --> W[Next.js workstation]
    W --> D[Static recorded export]
    W -->|Private loopback| A[FastAPI session and scope]
    A --> P[(PostgreSQL and pgvector)]
    A --> G[Bounded LangGraph workflow]
    G --> M[Eight read-only MCP tools]
    M --> R[Scoped retrieval and citation verifier]
    M --> F[Decimal calculations and policy comparison]
    R --> Q[Verified local Qwen]
    R --> P
    G --> H[Authorized human review]
    H -->|Exact draft and checkpoint| G
```

### Documents and evidence

Approved input enters a versioned catalog with integrity checks and private originals. Native PDF extraction and offline English OCR retain physical pages and supported table structures. The ingestion worker records immutable extraction runs. Evidence eligibility carries processing, access and review information into chunking and retrieval. [Document intelligence design](docs/architecture/10-document-intelligence-overview.md)

### Retrieval and grounded answers

The research stack includes lexical retrieval, E5 exact cosine, reciprocal-rank fusion and experimental reranking. The local MCP demonstration uses scoped lexical candidates. Budgeted Qwen context carries authorized spans and table cells. The verifier binds released statements to evidence and abstains when support is insufficient. [Hybrid retrieval](docs/architecture/14-hybrid-retrieval.md) · [Generation and citations](docs/architecture/16-rag-generation-and-citations.md)

### Financial and compliance analysis

Financial calculations use Decimal arithmetic over attributed, compatible statement versions. The engine covers debt-to-equity, current ratio, interest coverage, gross and net margins, operating cash-flow ratio, and returns on average assets and equity. Compliance compares written obligations against selected policy requirements, with effective dates and qualifiers. Both domains retain source references and limitations for review. [Financial engine](docs/architecture/22-financial-calculation-engine.md) · [Compliance and risk services](docs/architecture/24-banking-intelligence-services.md)

### MCP, orchestration and review

The eight tools are `search_evidence`, `get_document_page`, `answer_banking_question`, `compare_policy_requirements`, `assess_compliance_gaps`, `calculate_financial_ratios`, `assess_financial_risk` and `create_analytical_report`. A bounded LangGraph supervisor routes research, financial and compliance work. An authorized reviewer can approve or reject the exact interrupted draft. Local live checkpoints are process-local and are cleared on restart. [MCP inventory](docs/architecture/25-mcp-server.md) · [Workflow and review design](docs/architecture/26-multi-agent-orchestration.md)

## Evaluation

| Measured scope | Result |
| --- | --- |
| Task 602 required backend suite | 562 tests passed, including 71 PostgreSQL cases, with 92.10% coverage and zero skips |
| Independent synthetic Phase 3 retrieval | Recall@5 reached 100% over 106 answerable requests |
| Independent synthetic Phase 3 citations | Completeness was 96/96 for supported requests and 96/126 (76.19%) across the full corpus |
| Genuine local integrated workflow | Nine MCP calls reached review. An authorized reviewer approved the draft and rejected a separate draft. |

The synthetic evaluations measure supported inputs. Real SBP acquisition and extraction experiments have separate evidence and permission boundaries. Real regulatory evidence remains unavailable for analysis and real financial observations remain ineligible. [Phase 3 decision](reports/phase-03-acceptance-decision.md) · [Phase 4 results](reports/phase-04-banking-intelligence-validation.md) · [Live validation](reports/full-stack-integration-validation.md)

## Run locally

**Recorded workstation.** Use Node.js 22.17.1 and npm. Run from the checkout and open `http://127.0.0.1:3000`.

```bash
cd apps/web
npm ci
npm run dev -- --hostname 127.0.0.1
```

**Private live workstation.** Use Python 3.11, the pinned dependencies, disposable PostgreSQL 17 with pgvector, and the verified Qwen bundle for grounded answering. The runbook covers local secrets, model integrity, process startup and separate analyst and reviewer sessions. [Private launch](docs/runbooks/local-full-stack-development.md)

**Static release.** The public build emits static files with the live route disabled at build time. Use the Vercel setup and verification checklist once the owner authorizes deployment. [Public deployment](docs/runbooks/public-demo-deployment.md)

## Governance and limitations

BankIntel AI is an **educational AI engineering portfolio**. It is not production banking software, a credit decision system, or legal compliance certification. Borrower records are synthetic. Real SBP integration is limited to governed acquisition and extraction experiments. Consequential actions require authorized human review. The private live service uses in-memory checkpoints and a single process. Public review interactions affect the browser demonstration only. [Data governance](docs/architecture/04-data-governance.md) · [Threat model](docs/architecture/03-security-and-threat-model.md)

## Repository map

| Path | Contents |
| --- | --- |
| `apps/web` | Next.js App Router, strict TypeScript, Tailwind, Recharts and Playwright |
| `src/bankintel` | FastAPI, document intelligence, scoped retrieval, banking engines, MCP and LangGraph |
| `migrations` | Alembic schema history for PostgreSQL and pgvector |
| `tests`, `scripts` | Synthetic regression suites, model verification and local validation |
| `docs`, `reports` | Architecture decisions, runbooks and measured results |

[Changelog](CHANGELOG.md) · [Engineering roadmap](docs/roadmap.md)
