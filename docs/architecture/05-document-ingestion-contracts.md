# Document ingestion contracts

Phase 2, Task 201 implements a Python contract and offline intake evaluator in `bankintel.documents`. It validates manifests, registered provenance and local file bytes. Extraction result models define the handoff for later parsers and OCR. Product ingestion routes, extraction execution and durable storage are planned. The [identity ADR](../adr/0005-document-identity-and-provenance.md) defines canonical identifiers and replay behavior.

## Initial corpus and ownership

| Category | Candidate material | Ownership and selection |
| --- | --- | --- |
| Pakistan banking regulatory circulars and guidelines | Public circulars and guidelines indexed by the State Bank of Pakistan | Regulator remains the issuer. The corpus owner checks the official reference, applicable jurisdiction, effective dates, supersession and rights. |
| Public banking annual and financial reports | Official bank investor-relations publications or listed-company filings | The publishing bank is the originating institution. Curate issuer, accounting period, edition and amendments from the original publication. Review attachments and reuse rights separately. |
| Synthetic internal banking policies | Invented policy and revision pairs | Corpus owner records the generation method, version and date. Titles and contents identify each specimen as synthetic. |
| Synthetic compliance procedures | Invented procedural steps, evidence tables and escalation scenarios | Corpus owner maintains expected outcomes. All institutions, operations and records are fictional. |

A verified public metadata example is the State Bank of Pakistan's *Corporate Governance Regulatory Framework*, BPRD Circular No. 05 of 2021, dated 2021-11-22 in its official index. For this metadata-only example the effective dates and reuse rights remain unresolved. The index is the evidence reference. The corpus contains synthetic fixtures only, so this example has no local document, fingerprint, retrieval timestamp for the document bytes or intake manifest. [State Bank of Pakistan BPRD index](https://archive.sbp.org.pk/bprd/2021/index.htm)

The corpus owner controls registration and staging. The origin and institution match is a provenance consistency check. Operators still need to verify authenticity, rights and data suitability before admitting material. Follow the [data governance policy](04-data-governance.md). Real confidential material is excluded even when a manifest labels it Public or Internal.

## JSON manifest schema 1

| Field | Rules |
| --- | --- |
| `schema_version`, `version` | Version 1 schema and explicit source, document and version keys. The model exposes derived IDs while the JSON preserves the keys. |
| `title`, `institution` | Nonblank strings. Institution must match the registered publisher or synthetic generator's owning institution. |
| `provenance` | `public` requires an original HTTPS `source_url` and offset-aware `retrieved_at`. `synthetic` requires `generator`, `generator_version` and offset-aware `created_at`. |
| `access` and `rights` | Supported intake classes are Public and Internal. Confidential and Restricted are rejected. Rights states are `unreviewed`, `approved`, `denied` and `not_applicable`. Approved and denied require `decision_ref`. Public-origin records require an applicable rights state. |
| `dates` | Explicit states for publication, effective start and exclusive effective end. Use `known` with an ISO calendar date, `unknown` for unresolved applicable dates, or `not_applicable` for dates that do not apply. Equal or reversed known bounds are rejected. A backdated effective start is allowed. |
| `lifecycle` | Declaration of `active`, `superseded` or `withdrawn` at intake. Current business lifecycle requires a later managed record. |
| `supersedes` | Predecessor version key in the same document. First accepted version omits it. Revisions must name an accepted predecessor. |
| `relative_path`, `media_type`, `content_sha256` | Portable forward-slash path below the caller's staging root, declared media type, and exact file-byte digest. The allowlist is `application/pdf` and `text/plain`. |

Examples include the [synthetic original policy](../../tests/fixtures/documents/manifests/policy.json), [revision](../../tests/fixtures/documents/manifests/policy-revision.json), [metadata-only scenario with a synthetic placeholder file](../../tests/fixtures/documents/manifests/public-metadata.json), and [source registry](../../tests/fixtures/documents/sources.json). Each manifest is standalone JSON. `IngestionManifest.model_json_schema()` returns the schema. Python validators enforce semantic rules such as effective-date ordering and registry checks.

## Intake boundary and outcomes

`evaluate_manifest(raw, corpus_root, sources, accepted_versions)` takes UTF-8 JSON bytes, a trusted local staging root, and caller-owned source and version snapshots. It rejects repeated JSON keys, unknown fields and manifests over 64 KiB. It checks source and governance before opening a file. It rejects traversal, rooted and drive paths, alternate data stream syntax, symlinks and Windows reparse points below the staging root. It requires a regular file and streams up to the caller's limit, 20 MiB by default. The PDF signature and UTF-8 text checks are media sanity checks. They establish neither format validity nor safety for downstream parsing. The function performs local reads only. It never fetches URLs or executes document contents.

- `accepted` returns the validated manifest for the caller to record under its version identity.
- `duplicate` returns the previously accepted manifest after validating the newly supplied input.
- `rejected` returns a short issue code for JSON, governance, path, file access, fingerprint, or lineage errors.
- `quarantined` returns a short issue code for unsupported or mismatched media and oversized files. The caller owns any physical quarantine and retention actions.

Failures omit rejected input, absolute paths, URLs and filesystem exception details. Invalid manifests should be handled through this evaluator when emitting diagnostics. Successful manifests contain untrusted metadata and should be retained in controlled storage. Use a staging directory that untrusted processes cannot modify during validation. The evaluator checks path containment and bytes at validation time. It provides neither protection from concurrent filesystem replacement nor an atomic database write. Staging owns the file copy and guards against hard links to files outside its scope. Extraction must use the exact verified bytes or validate another copy before processing.

The rights state records the submitted review status. `allows_redistribution` additionally requires an independently trusted approval tied to the matching version, hash and decision reference. Rights checks fail closed for unreviewed, denied, non-applicable or Internal inputs. Admission and redistribution are independent decisions. Operations must establish that the approval is current before distributing material.

## Extraction handoff

`ExtractionResult` associates all blocks with one document version and reports complete, partial or failed status. A partial result has both usable blocks and error codes. A failure has error codes and no usable blocks. Blocks identify method, source page, section hierarchy from outermost heading to innermost, and paragraph, heading, list item or table payload. A table is a rectangular cell matrix with a leading header-row count. Merged cells need explicit representation before added to the benchmark.

Pages are **one-based physical source pages**. Printed labels and zero-based indexes must be mapped before emission. Known page counts bound every source page and page-specific error. Optional bounding regions use normalized coordinates with origin at the top-left and positive area. Confidence is optional and defaults to unknown. Producers may supply a score only when it represents a calibrated confidence for that block. Quality flags can record uncertain structure or missing content even when confidence is unknown.

The [baseline report](../../reports/document-intelligence-baseline.md) defines corpus coverage and the future extraction and OCR metrics.
