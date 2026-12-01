# ADR 0023 — Governed literal regulatory extraction

## Context

Task 401 provides obligation and policy contracts. Task 401C established a versioned publisher inventory, three provision-level amendment relationships and five unresolved relationships. The approved financial originals have a separate research purpose. Regulatory extraction needs an exact authority decision, sealed source evidence and reproducible material field associations.

## Decision

Use a bounded English grammar and a trusted authority binding for one publisher version and artifact digest. The service resolves the explicit extraction run through the existing catalog, evidence preparation and scope checks. It rechecks artifact integrity and the registry issuer for public sources. Terms reuse the existing obligation, applicability, threshold, date and amount contracts. Extra result metadata records the provision, material citations, temporal detail, references, disposition and review requirements.

Release literal evidence-supported candidates only when the full provision is inside the declared grammar and the run and local context qualify. Hold material exceptions, unresolved associations and cross-references for review. Keep the source phrase and exact coordinates. Verify candidates by reconstructing semantic interpretation and field citations from the selected run. Keep release separate from approval for legal use.

## Alternatives and consequences

- Open-ended parsing and model proposals would expand the verification problem and can lose exceptions or change associations. The selected deterministic configuration has an explicit grammar and independently authored controls. Model and hybrid extraction remain disabled.
- Rewrite or join pages to reconstruct prose only after the relationship can be verified. This task preserves page-local source blocks and records uncertain continuations.
- Preserve immutable results in memory. Existing artifact, version and extraction-run persistence gives reproducible provenance without creating compliance or approval tables.

[Engine and handoff](../architecture/23-regulatory-obligation-engine.md) · [Evaluation](../../reports/regulatory-obligation-extraction-evaluation.md)
