# Bounded query planning and financial evidence resolution

## Context

The Task 307 evaluation found relevant evidence for 174 of 175 required claims in the first five ranked parents, while 68 required claims reached the model. Only 57 of 145 answerable cases produced a fully verified answer. Unsupported question forms, ambiguous table interpretation and a missing OCR scope target occurred before generation. [Task 307 evaluation](../../reports/final-rag-evaluation.md)

## Decision

Use a deterministic, versioned query plan derived from the original question. Keep exact literal questions as a supported route. Recognize bounded question constructions and explicit local terminology. Selectors may narrow evidence already returned under an independent trusted scope. A question's date must agree with a trusted caller date when it supplies one. E5 exact cosine continues to rank the original question. Preserve the existing verified Qwen 1.5B runtime, requested-field context packing, literal claim verifier and pre-publication evidence checks.

Resolve native or manually prepared cells using exact governed column semantics, original row labels and coordinates. When a native table has zero declared headers, allow the narrow schema whose first row has a governed row-key label and recognized column names. This resolution leaves extraction evidence and header metadata intact. Duplicate headers for a requested field, repeated entity rows, uncertain structure and unsupported qualifications fail closed.

## Alternatives

A larger model or model-assisted planning would add inference cost and another source of ambiguity. The Task 307 model produced a correct answer whenever it received adequate eligible evidence. The measured Task 308 configuration uses deterministic interpretation. Semantic rewriting and fuzzy matching of financial labels were deferred because the application cannot use similarity alone to distinguish units and directions.

## Consequences

Question understanding remains bounded, and a correctly parsed request may have insufficient or conflicting evidence. Unsupported comparisons, exceptions, footnote-dependent values and merged tables require review or a supported request. Independent evaluation remains necessary before release. [Architecture](../architecture/18-query-planning-and-financial-evidence.md) · [Evaluation](../../reports/query-understanding-and-financial-evidence-evaluation.md)
