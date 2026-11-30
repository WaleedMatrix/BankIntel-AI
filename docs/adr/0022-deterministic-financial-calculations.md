# ADR 0022 — Versioned deterministic financial calculations

## Context

Task 401 provides immutable statement editions, explicit authorized evidence, exact amounts, reporting periods and scheduled facility components. Task 401C-R produced no eligible structured real SBP inputs. Financial arithmetic needs reproducible definitions and explicit limits before consuming an operand.

## Decision

Use a closed, immutable registry keyed by formula identity and version. Combine exact statement operands under one documented Decimal policy. Preserve original amounts, normalized units, explicit stock dates and intervals, statement editions and source references. Apply existing statement validation before calculation. Any invalid selected snapshot blocks this calculation convention. The evaluator records diagnostic categories without values or excerpts.

Use caller-owned access and verified-snapshot grants. Document cells and mapped dataset observations retain their original references and need an exact reverified snapshot grant. Derivatives with any document or dataset source carry Internal classification. Arithmetic and evidence access stay separate from rendering and export.

Store the result in memory. Its canonical SHA-256 binds the selected snapshots, subject, formula version and arithmetic policy. Redacted access failures expose category-only identifiers. No timestamp enters the digest.

## Alternatives and consequences

- Configurable expressions would broaden execution authority and create formula drift. An explicit registry allows review of each convention.
- Approximate arithmetic or implicit conversion would lose exact operands and make replay environment-dependent.
- A durable calculation ledger would need access, retention, audit and transactional publication rules. Current callers need reproducible local evaluation only. The existing database schema suffices.

[Implementation and handoff](../architecture/22-financial-calculation-engine.md) · [Evaluation and operational limits](../../reports/financial-calculation-evaluation.md)
