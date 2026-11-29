# Phase 3 RAG configuration

This decision accompanies [ADR 0017 on portable generation evaluation](0017-portable-generation-evaluation.md). The historical ADR and its references retain their original number and path.

## Context

Task 306C improved verified development answers from 5/45 to 44/45 when it narrowed the context to requested evidence records. The effect was measured on development fixtures with bounded question forms. Task 307 freezes the configuration before evaluating a fresh synthetic corpus and scores generation and retrieval independently.

## Decision

Use structure-aware evidence preparation, E5-small-v2 exact cosine retrieval, explicit document version and extraction-run selection, and Qwen2.5-1.5B-Instruct on a local CPU. The primary run uses five retrieved parents, at most five sources, a 768-token model input cap, a 96-token output cap and a 45-second generation deadline. The worker runs with a 4,096-token backend context, four CPU threads, temperature zero, seed 42 and zero GPU layers. Chat formatting and tokens come from the pinned model artifact. Keep the application verifier and source checks in the release path.

The raw question is the only input to requested-field parsing. The trusted caller separately supplies permitted classifications, candidate selections and effective-date scope. The answer carries only application-verified claims with physical page and original string or table-cell references. The PostgreSQL scope is checked at ranking and rechecked against authoritative evidence before packing, before inference and before answer publication where applicable.

Lexical retrieval and weighted reciprocal rank fusion remain available. Exact-reference guarding remains opt-in. MiniLM reranking retains its experimental status. These alternatives have development and regression evidence. They would require a separately frozen comparison before selection for general use. The approved portable Qwen 7B comparison remains deferred.

## Consequences

The configuration favors scoped, literal evidence and explicit abstention. The parser recognizes seven record types and a bounded grammar. Questions with broader paraphrasing, comparison operators, unrecognized table associations or procedural synthesis may require review even when a human can answer from the document. The unchanged verifier checks exact governed records and leaves general entailment unresolved.

Formal promotion depends on both the [fresh holdout results](../../reports/final-rag-evaluation.md) and the [Phase 3 validation criteria](../../reports/phase-03-rag-validation.md). This decision adds no application migration or public interface.
