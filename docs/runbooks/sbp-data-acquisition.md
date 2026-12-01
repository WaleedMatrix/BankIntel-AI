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

## Task 401C expanded authorization

The project owner authorized eligible private, noncommercial research with retention up to 365 days. Record the publisher's research-use basis, exact version and origin, named operator, retention owner and decision reference in each candidate approval. Review local embedding rights separately. Stop on a publisher refusal and retain diagnostic metadata. [Executed research batch](../../reports/sbp-401c-research-batch.md)

### Official EasyData exports

Use the official portal's dataset or series search for policy target rate `SBPOL0030` or monthly-average PKR per U.S. dollar `E00220`. Select the required period and export through the portal's published CSV workflow. Follow the publisher's sign-in instructions if the portal requires an account. Record the series, period, publisher attribution, official source URL and export conditions. Keep credentials, session links and API tokens out of receipts. The pilot could identify both series but could not establish their exact export URLs. [Official portal](https://easydata.sbp.org.pk/apex/f?p=10%3A1%3A0%3A) · [EasyData Help](https://easydata.sbp.org.pk/apex/f?p=10%3A10%3A16769607972284%3A%3ANO%3A%3A%3A)

### Import a publisher original held by the operator

Use the original bytes from the official download or export. Pin their SHA-256 in the exact candidate approval after verifying provenance, terms and format. Retain trusted operator attestation privately. The receipt records `version`, `request_url`, `final_url`, `content_sha256`, `size_bytes`, `retrieved_at`, `media_type` and `approval_ref`. The approval binds the request URL and SHA-256. The final URL must be on the same approved origin. Record actual provenance and timestamps from the acquisition.

```text
Get-FileHash -Algorithm SHA256 -LiteralPath PRIVATE_ORIGINAL
python -m scripts.sbp_corpus import-local --approval PRIVATE_APPROVAL.json --root PRIVATE_ROOT --input PRIVATE_ORIGINAL --receipt PRIVATE_RECEIPT.json
python -m scripts.sbp_corpus replay --approval PRIVATE_APPROVAL.json --root PRIVATE_ROOT
```

Continue with the structured or PDF case above after replay succeeds. Apply the same evidence and retention controls used for direct captures.

### Reviewed native range extraction

For a reviewed large original, keep the prior approval, receipt, original bytes and independently inspected `pdf-case` together. Use a fresh marked disposable PostgreSQL database for each source. The evaluator checks the exact digest and permission expiry before admitting the profile.

```text
python -m alembic upgrade head
python -m scripts.evaluate_large_financial_pdf --approval PRIVATE_APPROVAL.json --staging PRIVATE_STAGING --private-root PRIVATE_RUN_ROOT
```

Use `--retain-private-run` only in a governed private root when evaluating exact source coordinates. Review complete and partial sealed results through the existing eligibility policy. Extraction permission and transferable review confirmation are separate from local embedding permission. Retain metrics without original text in shared reports. [Task 401C-R results](../../reports/large-financial-document-extraction.md)

### Regulatory candidate preparation

The Task 403 shortlist remains pending source-specific research-use decisions. If a reviewed regulator original becomes available, use the existing exact-version approval and hashed replay before normal admission. Select the eligible sealed extraction run explicitly. Bind the authority decision to its exact version, artifact hash and issuer in the trusted caller, then use `RegulatoryExtractionService` with the authorized retrieval scope. Keep original passages and qualification evidence in private storage. Ordinary diagnostics use `ObligationExtraction.metadata()`. [Task 403 publisher review](../../reports/regulatory-obligation-extraction-evaluation.md)
