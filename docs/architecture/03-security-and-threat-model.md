# Security and threat model

The scope is the Phase 1 portfolio environment and proposed banking workflows. Phase 1 exposes health routes, uses generated test credentials and isolated databases for integration validation, masks configured passwords and SQL parameters in normal displays, sanitizes readiness errors, restricts interactive documentation to development and test, and runs the application image as UID/GID 10001. These controls provide foundation evidence only. Production banking security, regulatory compliance and certification require independent assessment.

## Assets, actors and trust boundaries

Protect credentials and workload identities, document originals and derivatives, access labels, queries and results, calculation inputs and outputs, approval decisions, audit evidence, model budgets and service availability. Likely actors include anonymous callers, mistaken operators, users exceeding their assigned roles, malicious document contributors, compromised workers or suppliers, and model or tool outputs acting on untrusted instructions.

```mermaid
flowchart LR
    Caller["Local caller"] -->|HTTP| API["Phase 1 API"]
    API -->|Psycopg connection| Data[("Phase 1 PostgreSQL")]
    Operator["Operator"] -->|Separate Alembic command| Data
    subgraph Planned["Planned trust boundaries"]
        User["User and enterprise identity provider"]
        Backend["Authorized backend"]
        Store[("Private data and audit stores")]
        Worker["Isolated document worker"]
        Models["External model or OCR provider"]
        Tool["MCP tool server"]
        Reviewer["Authorized human reviewer"]
        User -->|Verified identity| Backend
        Backend -->|Scoped data access| Store
        Backend -->|Jobs referencing untrusted files| Worker
        Worker -->|Scoped artifacts| Store
        Backend -->|Approved excerpts| Models
        Backend <-->|Scoped requests and untrusted responses| Tool
        Reviewer -->|Action-specific approval| Backend
    end
```

## STRIDE register

Phases refer to the [engineering roadmap](../roadmap.md). S denotes spoofing, T tampering, R repudiation, I information disclosure, D denial of service, and E elevation of privilege.

| ID | Threat and component | Impact | Mitigation | Verification | Phase 1 status | Target |
| --- | --- | --- | --- | --- | --- | --- |
| S-01 | Forged, expired or replayed identity at API/MCP | Impersonation | Verify signed tokens, issuer, audience and lifetime, scope delegated identities and protect approval replay | Reject expired, forged and wrong-audience tokens and replayed approvals | Planned | 2, 5, 7 |
| E-01 | Unauthorized API or cross-role retrieval through indexes, caches or citation links | Document and metadata disclosure | Enforce role and resource checks server-side before candidate selection and use, scope caches, recheck source access on citation resolution | Test role pairs, revoked access, vector and lexical search, caches and citation dereferencing | Planned | 2–3, 7 |
| I-01 | Credentials in settings errors, logs, image layers or local files | Database or service compromise | Mask sensitive values, inject credentials, split roles and use a managed secret store with rotation | Verify image context, seeded test redaction, role grants and rotation drill | Local masking and exclusion implemented. Managed rotation planned | 1, 7, 10 |
| I-02 | Sensitive originals, extracts or prompts leaked through storage or provider egress | Unauthorized disclosure and persistent copies | Admit approved public or synthetic data, inherit labels, scope storage access, minimize and mask egress | Exercise denied downloads, derivative access, export redaction and provider boundary tests | Repository data rules in place. Runtime controls planned | 2–3, 7 |
| E-02 | Direct prompt injection in chats or indirect injection in documents and tool responses | Instruction override, disclosure or unsafe action | Treat all content as untrusted evidence. Keep tool permissions and action decisions in trusted code | Use adversarial synthetic prompts, embedded document instructions and malicious tool outputs to verify no forbidden access or effects | Planned | 3, 5–6 |
| T-01 | Poisoned, swapped or stale inputs in ingestion and indexing | Misleading evidence or corrupted search | Admit reviewed sources, hash immutable versions, validate extraction and quarantine anomalies | Inject modified or revoked versions and verify exclusion and reindex behavior | Planned | 2–3 |
| E-03 | MCP tool misuse or unauthorized agent action, including retried approved effects | Unauthorized changes or external submission | Allowlist typed tools, authorize every invocation, bind explicit human approval to exact action and reauthorize. Use idempotency | Attempt cross-role calls, altered or expired approvals and duplicate execution | Planned | 5–7 |
| T-02 | Incorrect financial formulas, precision or rounding | Misstated exposure or ratios | Use versioned deterministic formulas with Decimal or integer minor units and explicit rounding | Reconcile reference calculations and test edge cases, currency and rounding rules | Planned | 4 |
| T-03 | Invented or out-of-date regulatory citations | Misleading compliance findings | Require verified passages, jurisdiction and effective date, and abstain on insufficient evidence | Evaluate citation entailment and reject stale, fabricated or revoked references | Planned | 3–4, 8 |
| R-01 | Audit records altered or omitted by a user or operator | Loss of accountability | Protected append path, defined retention and separately verified integrity | Deny unauthorized mutations and reconcile decisions with execution records | Planned | 2, 7–8 |
| D-01 | Pool exhaustion, costly model calls or malicious document processing | Unavailable services or exhausted budgets | Bound pools, request sizes, parsing resources, concurrency, retries and provider budgets | Exercise pool saturation, worker timeouts and controlled load | DB pool and probe bounded. Broader limits planned | 1–3, 7–8 |
| T-04 | Compromised dependency, action or image | Arbitrary code or leakage | Pin reviewed versions and digests, audit Python dependencies, add artifact integrity and OS scanning | Verify pins and audit execution, test scan gates and inspect artifacts | Action/image pins and Python audits implemented. Artifact hashes and OS scanning pending | 1, 10 |
