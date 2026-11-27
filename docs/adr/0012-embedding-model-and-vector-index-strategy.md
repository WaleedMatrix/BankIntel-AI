
# ADR 0012 — Embedding model and vector index strategy

Status: Accepted for internal Task 302 indexing and evaluation.

## Context

The evidence layer rebuilds immutable chunks from an explicitly selected extraction run. Neural encoders have different token limits, pooling rules and model spaces. A single authoritative chunk can require several bounded model inputs, particularly for a financial table row with long descriptive cells.

## Decision

Use CPU ONNX Runtime and the tokenizer published with each immutable model revision. The model registry pins every needed artifact by size and SHA-256. The operator provisions it into a private directory. Inference passes verified model bytes to a CPU-only session. The runtime loads in the explicit worker or evaluator process.

Use `intfloat/e5-small-v2` provisionally for the synthetic banking benchmark. Its published query and passage prefixes, attention-mask mean pooling, L2 normalization, and 512-token limit form one embedding space. The development split favored E5 on ranking quality. MiniLM was smaller and faster in the local comparison. The held-out split was scored after selection. [Evaluation evidence](../../reports/embedding-model-evaluation.md)

Rebuild Task 301 chunks and prepare model-bounded inputs as derivatives. Retain parent chunk identity, exact offsets or cell coordinates, and input digests. Preserve trusted table rows and separate contextual headers. Split long rows by cell, with explicit source coordinates and the original currency strings. Reject an indivisible unsupported input with a typed error.

Use PostgreSQL float32 pgvector storage with separate model, generation and segment records. Use the model identity, inference fingerprint and chunk-set identity to address a generation. Insert the generation and its segments, then seal within one transaction. Historical generations survive revision and configuration changes. Same-input replay compares source descriptors and float values with a numerical tolerance. Explicit model-space, generation and access filtering precedes exact cosine ranking.

## Alternatives and consequences

- PyTorch and Sentence Transformers provide broad model coverage and have a larger dependency footprint. All candidates shipped usable unquantized ONNX graphs, so the runtime can remain a dedicated optional CPU image.
- General-purpose retrieval benchmarks describe different queries and evidence. The local synthetic judgments support a provisional task-specific decision with a small sample. Later validation needs independently reviewed retrieval judgments and representative banking data.
- HNSW adds a build and memory cost. The local exact comparison uses fewer than 40 parent candidates and the PostgreSQL validation uses six vectors. Exact ranking measures the local baseline and supports predictable eligibility filtering. Keep the generation space/access B-tree and defer approximate indexing until a larger governed corpus warrants comparative recall and latency measurement.
- Persisting every chunk and its text would increase duplication and retention exposure. The index stores source identity, immutable preparation settings, offsets, table-cell mappings and input fingerprints. Rebuild and verify against the authoritative extraction run when the selected generation is used.
