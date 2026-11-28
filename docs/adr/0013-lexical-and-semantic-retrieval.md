
# ADR 0013 — Lexical and semantic retrieval

Status: Accepted for the internal Task 303 baselines.

## Context

Banking retrieval needs exact matches for identifiers and signed amounts, alongside tolerance for paraphrased requirements. Passage rankings also need to preserve explicit version, run and access decisions. The sealed embedding index may contain multiple vectors for one parent and may keep generations that have since fallen outside the selection policy.

## Decision

Use an explicit trusted candidate scope for both engines. Resolve the accepted version and chosen extraction run through the existing catalog and history, apply the Phase 2 review rules and reject stale evidence before ranking. Check lifecycle, successor and date facts again in the ranking statement. Reconstruction verifies the parent identity and selected index derivative and returns exact source spans or the complete authoritative table with the parent's row and note ranges.

Use versioned PostgreSQL `tsvector` projections with GIN and native `ts_rank_cd`. Keep source title, section, original evidence, structured cells, source identifiers and generated context distinct while constructing each projection. Evaluate direct weighted and unweighted profiles. Use bound query atoms and PostgreSQL's plain and phrase constructors, plus exact tokens for recognized numeric values and identifiers. Store only the derived vector and metadata needed for integrity checks. Publish a complete generation transactionally and retain historical generations. [PostgreSQL text search](https://www.postgresql.org/docs/17/textsearch-controls.html) · [GIN documentation](https://www.postgresql.org/docs/17/textsearch-indexes.html)

For semantic retrieval, use the verified Task 302 E5 provider and selected pgvector generations. Require exact model and inference identities. Use exact cosine distance and keep the closest segment per parent before the parent limit. Stable ties use segment ID within a parent and parent ID in the final order. A result includes the winning segment ID and authoritative parent. Distances and lexical ranks keep their own meanings.

## Alternatives and consequences

- External search infrastructure would add replication, authorization and operations requirements. PostgreSQL supports the comparison in the existing transaction and local deployment boundary.
- A user-facing query language would increase syntax and policy complexity. Limit the baseline to plain terms, quoted phrases and recognized literal references. English stemming and stop words, and the simpler dictionary, are compared explicitly.
- Approximate search and segment-first limits were considered. The present corpus is small, and exact per-parent ranking yields the requested number of eligible distinct parents when available. ANN comparison can wait for a larger governed corpus.
- Reconstructing authoritative chunks during a request costs more than trusting cached prepared text. It keeps identity and evidence checks at the read boundary. Revisit the cost only with protected, versioned caching and measured workloads.

Task 304 inherits distinct raw rankings and canonical parent IDs. Keep the frozen Task 302 data as regression evidence. Task 307 needs a separately frozen final corpus and independent judgments. [Benchmark evidence](../../reports/retrieval-baseline-evaluation.md)
