# SBP and bank source acquisition

Run metadata validation before selecting any candidate.

```text
python -m scripts.sbp_corpus validate
```

Use the publisher index and exact artifact URL to document the local-use decision. Choose a small PDF, a publisher XLSX component or a public CSV export whose headers and coordinates can be independently reviewed. Confirm terms for the exact publication and source origin. Record analysis, local embeddings, retention, allowed quotation, demonstration and redistribution separately. The candidate inventory permits metadata review. Operational capture requires a trusted approval file.

Keep that file, source bytes, private annotations and observations in a precreated private root. Use an ignored `artifacts/` location or a private directory outside the checkout. The approval JSON uses `AcquisitionApproval` fields for version, artifact URL, local rights review and decision reference, the published permission evidence URL, operator, retention owner, end date and purpose. Include a publisher-supplied SHA-256 when available and set the local embedding flag only after separate approval. The policy owner is responsible for retaining the decision record and for access to this root.

```text
python -m scripts.sbp_corpus capture --approval PRIVATE_APPROVAL.json --root PRIVATE_ROOT
python -m scripts.sbp_corpus replay --approval PRIVATE_APPROVAL.json --root PRIVATE_ROOT
```

Repeat one approved capture at a time and respect publisher rate limits. Record blocked, HTML, oversized and unverified responses as unavailable cases. A changed approved byte stream requires a new explicit version review. Preserve the original captured version and receipt.

## Structured case

Build a private mapping for the named worksheet or CSV and its version. Confirm the source series label, printed period, unit and qualifications from the original. Record their row and column directly. Specify explicit population, accounting and reporting basis, revision and measure. Prepare a separate reference file before scoring.

```text
python -m scripts.sbp_corpus structured --approval PRIVATE_APPROVAL.json --root PRIVATE_ROOT --mapping PRIVATE_MAPPING.json
python -m scripts.score_sbp_structured --observations PRIVATE_OBSERVATIONS.json --truth PRIVATE_TRUTH.json
```

Use observe-only comparison outputs, preserve original strings, and apply the same access and retention terms to derivatives.

## PDF case

Independently inspect physical page count and define a job expectation before running the benchmark. Choose the reviewed lifecycle explicitly, with availability to retrieval and effective dates reviewed separately.

```text
python -m scripts.sbp_corpus pdf-case --approval PRIVATE_APPROVAL.json --root PRIVATE_ROOT --physical-pages PAGE_COUNT --expected-job completed --lifecycle REVIEWED_LIFECYCLE
python -m scripts.evaluate_public_documents PRIVATE_PDF_CASE.json PRIVATE_ROOT DISPOSABLE_ARTIFACT_ROOT
```

Pass the private generated case file and staging directory to the existing benchmark. Set the existing test database settings for disposable PostgreSQL with `bankintel.disposable=on`, use a separate private artifact root and configure English Tesseract. Review the final run, partial status, pages and table flags. Select an eligible version and run explicitly through `ScopeResolver`. For a separately authorized local embedding run, use the existing structure-aware chunker, pinned E5 tokenizer and model, and `EmbeddingStore.publish`. Enable only that exact generation in the trusted retrieval scope. Keep the private receipt, local-use and embedding approval, query judgments, redacted metrics and cleanup responsibility together. [Local development](local-development.md) · [Phase 3 capability](../architecture/19-phase-03-capability-boundary.md)

Release artifacts and derived text through a separate policy review. The storage and approval boundary applies to renders, chunks, vector generations, annotations and backups. [Corpus decisions](../../reports/sbp-corpus-integration.md)
