# Neural reranking and bounded query features

`RerankingService.search` accepts the original `SearchQuery`, an explicit `TrustedRetrievalScope`, and a `RerankConfiguration`. The caller supplies a reusable `OfflineReranker` loaded from a pinned local bundle. [Architecture decision](../adr/0015-neural-reranking-strategy.md)

```mermaid
flowchart LR
    Q["Original query and trusted scope"] --> R["Lexical, cosine or scoped RRF candidates"]
    R --> A["Verify selected generations and source evidence"]
    A --> P["Prepare exact tokenizer pairs and source mappings"]
    P --> N["CPU ONNX relevance logits"]
    N --> M["Select best segment per parent"]
    M --> V["Revalidate final candidate scope"]
    V --> O["Original evidence, ranks, pair references and diagnostics"]
```

## Candidate and scope boundary

The first stage uses Task 303 or Task 304 with explicit generation IDs and the caller's authorized scopes. Configured candidate depth bounds parents. The service verifies the exact generation, evidence and version/run before constructing any model pair, then verifies the final parents before release. A conflicting index, stale successor, denied scope, failed extraction or unreviewed partial extraction cannot enter model inference through reranking. The original retrieval result retains the complete authoritative table or exact text and physical locations.

## Pair preparation and inference

MiniLM uses the pinned uncased BERT WordPiece tokenizer in pair mode. The graph accepts 512 tokens including the three BERT special tokens. Query and evidence counts are checked independently and against the joint encoding. Pairs use the original query and a separately attributed evidence representation. Section context is added if it fits. A pair fingerprint binds the original query and rendered input, and its segment reference binds the parent, model, token counts and source spans.

Oversized content splits across source fragments and bounded spans. Financial numeric strings stay intact. Table parent rows and notes are kept distinct from contextual headers. Row-level segmentation carries earlier headers. Cell fallback carries the matching column headers, row and cell numbers and exact subspans. Indivisible inputs that exceed the budget fail explicitly. A request scores at most 256 pairs and at most 32 segments per parent. Defaults allow 128 pairs, depth 10 and a 30-second total deadline.

The runtime checks verified bytes before loading the self-contained ONNX graph. It validates the CPU-only session, input signature and finite single-logit output. It pads batches locally. Two CPU threads and batch size eight are the defaults. Preparation and inference run on worker threads. A service instance serializes admitted inference calls and keeps ownership of active CPU work until it exits, including after cancellation.

## Ranking and failure policy

The ranking uses each parent's maximum raw logit. Equal segment scores favor the earlier sequence, then segment hash. Equal parent scores favor the first-stage rank, then parent ID. The original ranking and raw evidence remain attached. Larger segment counts create more opportunities for an extreme score. Neural logits are ordinal relevance signals.

Empty requests return an explicit empty result. Optional availability fallback keeps the original order and marks the result as fallback, with a fresh authorization check. Corrupt bundles, incompatible model pins, pair limits, inference errors, deadline failures and uncertain evidence raise typed issues. Model inputs and evidence text stay in the process and are excluded from diagnostic output. Runtime provisioning is explicit.

## Query features and Task 306 handoff

Use the existing standalone exact-reference recognizer to annotate explicit identifiers and signed currency or percentages. If the trusted configuration enables the hybrid exact guard, preserve its applied flag. The original query always reaches the pair tokenizer. Natural-language dates, acronyms and bare numbers have no scope authority. Date and version restrictions continue to come from trusted selection.

Task 306 can consume the ordered `RerankResults.results`, use the embedded authoritative source locations, and inspect original rank, reranked position, winning pair and fallback state. Query understanding remains deterministic and tied to the frozen Task 305 boundary. [Benchmark](../../reports/neural-reranking-evaluation.md) · [Hybrid retrieval](14-hybrid-retrieval.md)
