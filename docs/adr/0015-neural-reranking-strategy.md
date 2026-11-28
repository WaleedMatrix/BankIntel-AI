# ADR 0015 Offline neural reranking

## Status

Accepted as an internal experimental retrieval option.

## Context

Task 304 supplies authorized parent evidence with independently interpretable lexical, cosine and reciprocal rank scores. The frozen synthetic development queries can compare cross-encoders. The reused holdout measures regression.

## Decision

Use an explicitly supplied, verified MiniLM ONNX sequence classifier on CPU. Pin the graph, tokenizer and upstream card per revision. Reuse the optional E5 runtime packages and artifact verifier. Score the original query paired with bounded, source-mapped evidence. Keep the maximum logit per parent and retain both the original rank and the winning pair. Check candidate eligibility before preparing pairs and recheck the returned parents after scoring.

Keep lexical, exact cosine and both RRF configurations as first-stage options. Use the existing optional exact-reference guard for hybrid requests that ask for it. Retain original query text throughout. Candidate selection and inferred scores remain request-local.

## Alternatives and consequences

Concatenated strings would lose the model's pair-specific separators and token types. Silent truncation would risk dropping qualifications and financial cells. Adding first-stage and neural scores would require calibration across distinct score distributions. Model downloads during API startup would make behavior dependent on external availability. The chosen design adds CPU latency and leaves maximum-segment length bias as an evaluation concern. [Model and benchmark evidence](../../reports/neural-reranking-evaluation.md)
