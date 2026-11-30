# ADR 0014 Hybrid retrieval and reciprocal rank fusion

## Status

Accepted for internal candidate generation.

## Context

Task 303 returns independently governed parent-level PostgreSQL ranks and exact E5 cosine distances. The engines differ in score scale and coverage. Both preserve a selected generation and evidence identity.

## Decision

Fuse one-based parent ranks using weighted reciprocal rank fusion. Retain raw component scores and contribution values for inspection. Reject contradictions in the verified chunk-set identities and reconstructed evidence. Take the final top-K after the candidate union, then recheck the chosen evidence against the catalog and both generation tables.

Use sequential execution by default, with an explicit concurrent option that opens independent branch sessions. Limit the total request time. Require an explicit policy to return a labeled lexical-only result when the semantic model is unavailable. Availability of a branch and absence of candidates are reported separately. The exact-reference guard is opt-in and applies only to recognized standalone lookups with matching lexical coverage.

## Alternatives

Adding normalized component scores would require a calibration method across query types and versions. A lexical-first strict cascade would lose semantic-only candidates. A shared concurrent database session would violate the session concurrency boundary. Persisting request-time fusion would duplicate existing durable index and evidence state.

## Consequences

Fusion preserves the independent rankings and can be reproduced from explicit configuration and generations. Candidate depth can change final order. Results carry access and source metadata and remain subject to the caller's authorization policy. Each branch checks eligibility before ranking, with a common statement snapshot at final release. Native inference already running in a worker thread may finish after an async request timeout. The [evaluation report](../../reports/hybrid-retrieval-evaluation.md) records the selected experimental configuration and costs.
