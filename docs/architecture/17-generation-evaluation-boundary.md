# Grounded generation evaluation boundary

Task 306B separates source availability, tokenizer-driven packing, draft behavior and deterministic verification. It keeps the Task 306 reference judgments, five E5 candidates, the exact evidence scope and the closed draft grammar. The optional requested-only mode drops unrequested derived records after checking the full candidate pool for conflicts and unusable records. An original fragment or complete table row can still contain related evidence, including instruction-like text.

## Measuring the stages

The study reconstructs actual PostgreSQL candidates and verifies their version, run and scope. It compares the retrieved original fragments or row and column coordinates against independently authored records. It scores the context only when the relevant anchor appears in a complete prompt. It records model-specific token counts, required evidence omitted, optional omissions, conflicts and located table anchors. Retrieval and context recall use required reference claims as the denominator. A multi-source case counts as covered only when all its references are present.

The oracle restricts the already authorized scope to independently selected versions and original anchors. It uses the same tokenizer, extraction text and model grammar. Reference values and judgments remain separate from the payload. Derived literal fields in a prompt come from the original governed records. Known-correct and minimally changed negative drafts use the actual parser and verifier independently of inference. A valid source identifier only establishes which supplied record the draft selected.

Historical failure reasons come from the preserved Task 306 artifact. New replay and live diagnostic stages provide separate measurements, and historical draft details stay unresolved when the original artifact lacks them. Live primary causes where supported are followed by secondary signals such as unrequested claims, repeated slots, wrong values or units, invalid citations and incomplete output. The dry-run extractive baseline uses the same candidate authorization, conflict rules, source-owned references and exact verifier. It labels supporting original evidence and evaluates relevance independently.

## Portable authority and inference

```mermaid
flowchart LR
    A["Fixed scoped synthetic corpus in disposable PostgreSQL"] --> B["Private authority snapshot"]
    B --> C["Review exact projection and authorize digests"]
    C --> D["Approved synthetic inference bundle"]
    D --> E["Offline pinned CPU or GPU worker"]
    E --> F["Untrusted returned drafts"]
    B --> G["Local reconstruction and verification"]
    F --> G
    G --> H["Scored claims and abstentions"]
```

The export projector accepts only exact Public fixtures from the versioned development corpus. It validates provenance, artifact digest, extraction identity and original locations and content against those fixtures. It excludes Internal synthetic cases and arbitrary Public sources. Approval binds both the private snapshot and its canonical inference projection. Only the approved projection travels. It contains stable case IDs, prepared chat messages and minimal source anchors. Actual judgments and full authoritative candidates stay local.

The standalone offline worker uses a verified runtime and model files, the embedded chat template and a real tokenizer. Its package has no fixture, judgment or authority-file dependency. It rejects a fixed case that exceeds its model-specific budget. The import stage checks canonical encoding, the claimed model pin, case identity and order, evidence digest, resource envelope and draft schema. It reconstructs source IDs from the local snapshot and applies the production verifier. Worker metrics remain reported measurements from the worker environment.

The stronger-model track has a pinned Linux x64 Qwen 7B CUDA manifest and CLI procedure. Execution and GPU measurements require a separately approved device and are pending. [Runbook](../runbooks/stronger-model-evaluation.md) · [Diagnostic report](../../reports/generation-quality-diagnostics.md)

Task 306C freezes a baseline and requested-field bundle with the same Public synthetic case inventory and generation configuration. A versioned return envelope binds each draft to its precise context digest and the shared configuration digest. Its declared status describes worker execution. Failed cases return safe codes and metrics without draft text. The local verifier owns the claim, citation and access decision. The earlier portable format remains available for reproducing Task 306B. [Experiment and measurements](../../reports/stronger-model-comparison.md)
