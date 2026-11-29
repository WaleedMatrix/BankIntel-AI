# ADR 0017 Portable generation evaluation

## Decision

Use the frozen Task 306 development corpus to separate retrieval, packing, draft generation and application verification. Keep the existing literal-record verifier and source checks. Compare requested-field packing as an explicit request mode. It removes unrequested derived records after the full candidate conflict check and preserves the verbatim original evidence.

Use a private authority snapshot and a separately approved, digest-bound inference projection for external evaluation. Generate the snapshot from the fixed Public synthetic fixtures through disposable PostgreSQL and authoritative reconstruction. Keep the snapshot and reference judgments under local control. Treat imported model drafts as untrusted and apply the same parser and verifier locally.

## Alternatives and consequences

Sending the database or catalog to external compute would widen the exposure and allow uncontrolled retrieval changes. Broadening the verifier for paraphrases ahead of diagnostic evidence would mix semantic capability with model quality. A frozen projection instead allows the same source map and questions across CPU and GPU. It requires explicit approval for every changed payload and leaves semantic entailment as a separate problem. Model performance measurements depend on host and runtime. [Evaluation design](../architecture/17-generation-evaluation-boundary.md)
