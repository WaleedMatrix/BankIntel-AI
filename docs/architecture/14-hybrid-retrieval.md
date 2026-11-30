# Internal hybrid retrieval

`HybridRetrievalService` takes a `SearchQuery`, a `TrustedRetrievalScope` and a `HybridConfiguration`. It uses both Task 303 methods and returns `HybridResults`. The existing lexical and semantic entry points remain available. [Architecture decision](../adr/0014-hybrid-retrieval-and-rank-fusion.md)

```mermaid
flowchart LR
    S["Trusted version, run and generation selections"] --> L["Scoped PostgreSQL lexical parents"]
    S --> E["Scoped E5 exact cosine parents"]
    L --> F["Check chunk-set compatibility and fuse ranks"]
    E --> F
    F --> K["Apply optional exact guard and final top K"]
    K --> V["Verify authoritative evidence with a common final database snapshot"]
    V --> O["Ranked parent evidence and branch diagnostics"]
```

## Candidate identity and ranking

The service combines at most 50 parents per branch and returns at most 50. A weight of zero disables that branch. Positive weights must be between 0.000001 and 100, the smoothing constant between 1 and 1,000, and the request deadline between 50 milliseconds and 120 seconds. The conventional configuration uses two equal weights with smoothing of 60, depth 20 per branch, final depth 10 and a 30-second timeout. The development selection is recorded in the [evaluation report](../../reports/hybrid-retrieval-evaluation.md).

For each parent, RRF sums `weight / (smoothing + one_based_rank)` over the branches where it appears. Ties favor the smallest observed component rank, then the canonical parent ID in ascending order. Parent identity binds the version, sealed run, chunking configuration and source anchors. If both branches carry generations for the same version and run, they must reproduce the same chunk-set ID. A matching parent must also have identical reconstructed evidence. Duplicate parents or conflicting provenance fail safely. A valid one-branch candidate retains its contribution.

Each contribution carries its method, generation, one-based rank, raw native score, score kind and reciprocal amount. The semantic contribution also carries the winning segment and model/inference identity. Lexical cover density sorts descending and cosine distance ascending. The fused score is a ranking value. The evidence payload retains the full authoritative table or original text, exact physical sources, and date, review and access metadata.

## Eligibility and consistency

The trusted caller establishes version/run authorization. Both branches independently reapply the same catalog, access, date, lifecycle, extraction and review rules before ranking. Each sees only its explicitly selected generation IDs. A target with no ID for one branch has intentional uneven coverage. A supplied ID that is missing or unsealed raises an error for eligible evidence. The semantic branch checks the actual E5 model and inference configuration. Disabled branches issue no queries.

Branches can use sequential or concurrent execution. In concurrent mode each opens its own database sessions. The request preserves the two published generation selections and any historical or publication cutoffs. Individual branch reads may observe different PostgreSQL snapshots. Both branches verify immutable evidence independently. Before returning the final parents, the service re-resolves their authoritative scope and checks the selected generation headers together in a single SQL statement. Eligibility drift at release fails the request. Callers must authorize later use independently.

## Empty results, failures and exact lookups

`EMPTY` means a branch completed with a typed empty-result reason. `COMPLETE`, `DISABLED` and `FAILED` identify the other branch outcomes. The default strict policy reports a safe failure for an unavailable model, an unavailable or incompatible selected generation, database failure, a timeout, invalid scope or inconsistent evidence. The only opt-in fallback returns explicitly degraded lexical evidence when the semantic model is unavailable and lexical completed. The lexical results still pass final authorization and evidence checks. Timeouts cover preparation, both branches, fusion and final verification. Existing CPU work can finish behind the canceled async request.

The optional exact-reference guard accepts the Task 303 normalized standalone identifier pattern, or a numeric input with a currency symbol or percent sign. It relies on exact lexical tokens attributed to source fields, so similar numeric suffixes and signed amounts remain distinct. The branch diagnostics must establish lexical coverage for every eligible semantic version. For such a query, the guard retains lexical exact-match parents and records that it applied. Natural-language questions, standalone ambiguous digits, missing branch coverage and execution fallback use ordinary fusion.

## Task 305 handoff

Task 305 can request an explicitly bounded candidate list with `HybridConfiguration.limit` and preserve every returned `HybridHit` parent ID, source, component rank and generation through later ranking. The candidate depth bounds recall. Production authorization, calibrated answerability and larger-scale retrieval evaluation remain scheduled work. [Evaluation report](../../reports/hybrid-retrieval-evaluation.md) · [Task 303 retrieval](13-retrieval-services.md)
