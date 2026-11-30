# ADR 0016 Grounded generation and verification

## Decision

Add a stateless internal generation service with explicit retrieval scope and a single verified local CPU model process. Use the existing E5 exact-cosine default. Preserve selectable PostgreSQL lexical, RRF and optional neural reranking. Development comparison uses official Qwen and SmolLM2 Q4_K_M instruction checkpoints when the pinned artifacts can be provisioned.

The model writes a bounded draft. Application code recognizes a closed set of direct informational questions, binds them to exact text or table records, validates the draft, and renders only verified claims. Unsupported language, unsupported values, missing generations, ambiguous sources, conflicting eligible facts and model failures have explicit outcomes. Model instructions and evidence contents confer no authority.

## Alternatives and consequences

A hosted generator would introduce an egress boundary for Internal evidence. Generic semantic inference and a learned entailment score would require independent calibration. Unrestricted free text would permit claims outside citation validation. A local grammar and literal-record verifier create a controlled useful subset with explicit abstention. CPU inference adds latency and need for private local artifacts. [Implementation and limitations](../architecture/16-rag-generation-and-citations.md)
