
# Embedding generation and indexing

Task 302 turns accepted Task 301 evidence into versioned CPU embeddings. Provisioning, evidence selection, inference and publication are explicit internal operations. [Model decision](../adr/0012-embedding-model-and-vector-index-strategy.md)

```mermaid
flowchart LR
    O["Operator"] --> P["Provision pinned ONNX and tokenizer"]
    P --> B["Verify manifest and artifact bytes"]
    C["Trusted version and run selection"] --> E["Prepare eligible evidence"]
    E --> H["Rebuild validated chunk set"]
    H --> I["Model-sized representations and provenance"]
    B --> R["Offline CPU encoder"]
    I --> R
    R --> V["Validate vectors and atomically seal generation"]
    V --> D[("PostgreSQL and pgvector")]
    D --> X["Scoped exact comparison for validation"]
```

## Model and input identity

The registry pins the repository, immutable Git revision, license, SHA-256, tokenizer, prefixes, limit, pooling and 384-dimensional normalized output. An operator determines which registry entry and private directory a worker can use. Artifact names are allowlisted. The downloader accepts HTTPS on official upstream hosts, verifies expected size and digest, and publishes verified files atomically. Local loading verifies bytes again and passes the graph in memory to ONNX Runtime. The provider uses the CPU execution provider and disables runtime telemetry. The base FastAPI and ingestion workers remain independent of the optional runtime.

The model ID hashes canonical registry metadata, and input IDs hash the corresponding parent ID, model ID, ordinal, representation, exact token count and source mapping. The inference fingerprint includes runtime, tokenizer and numerical library versions, thread and batch settings, and representation schema. SHA-256 uses the Task 301 canonical JSON rules with separate domain strings. Vectors are finite nonzero unit vectors and have the model's declared dimension. Equal dimensions can belong to different spaces.

Encoding includes the model's query or passage prefix, extracted context, and exactly the special tokens inserted by its own tokenizer. Encoding has padding and truncation disabled. The provider validates length and actual token count before executing a batch, and pads only to the batch width with attention masks. Supported table rows preserve typed evidence in the parent. Derived rows may have repeated header context. An oversized row is split by original cell, with row, column, label, header context and exact subspans for long cells. Oversized prose preserves original block offsets. The adapter may omit disproportionate optional context and records that decision. An input whose required content cannot fit fails before a generation is published.

## Persistence and eligibility

`EmbeddingIndexer.publish` resolves an explicit accepted version and selected extraction run through `EvidencePreparation`, builds the authoritative chunks, and invokes the model outside the write transaction. Any trusted caller verifies resource authorization and review. Extraction flags, dates and access remain authoritative on the document/run and rebuilt chunk set. The source check rejects failed runs, unreviewed partial or flagged evidence, incompatible access, and outside-scope versions. An uncertain table stays in the chunk exclusion ledger.

The model row stores canonical identity and artifacts. The generation references the accepted version and sealed run and records access, date selection, review confirmation, chunk configuration, chunk-set and evidence digests, and inference configuration. The segment row stores the parent ID, ordinal, exact token count, input digest, source mapping and vector. It does not duplicate the original source or model-input text. The model-space and dimension foreign keys, vector dimension/norm check and seal triggers verify durable shape and completeness. Failed generation attempts surface typed errors. Published generations have a seal and database creation timestamp.

Replaying the same generation key with identical descriptors and componentwise vector differences at most `1e-5` returns the existing ID. Larger differences cause a conflict. A new model ID or configuration gets a separate generation. The source extraction history remains immutable. Reconstruction requires the exact explicit authorized selection and matching model and configuration. It rebuilds and verifies the chunk set and input descriptors against the stored data.

## Exact validation and Task 303 handoff

The PostgreSQL helper accepts a trusted explicit set of generation IDs that has already passed resource, lifecycle and effective-date checks. It filters access, dimensions and model identity before computing cosine distance. The smallest distance represents each parent when multiple model-input segments exist. Stable ties use the parent chunk ID. The evaluation harness applies comparable eligibility and scores common parents with exact cosine similarity. A high similarity score alone supplies no calibrated evidence of answerability. [Benchmark results](../../reports/embedding-model-evaluation.md)

Task 303 can consume sealed generation identifiers and the verified `EmbeddingIndexer.reconstruct` result. The application must recheck authorization, current version eligibility and retention when selecting or resolving candidates. Keep document text, vectors and source mappings in the trusted environment. Treat both text and vector derivatives as sensitive when their source is Internal. Authorization, production candidate selection and lexical ranking belong to their scheduled work. [Data governance](04-data-governance.md)
