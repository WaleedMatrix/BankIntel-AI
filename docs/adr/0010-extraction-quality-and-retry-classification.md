
# ADR 0010 — Extraction quality and retry classification

**Status:** Accepted for Task 207

## Context

The H.8 public release returned complete text with no structured table. Existing PDF code emits an error for a flagged unsupported table, but the ruled-table detector can miss a borderless grid altogether. The result contract defines complete as nonempty evidence without errors. It gives no guarantee about unobserved content. Independently, OCR emitted one code for both the fixed per-document page cap and process slot contention. Ingestion mapped that code to a retryable busy outcome, causing the historical FDIC scan to repeat an unchanged budget.

## Decision

Allow the trusted request configuration to specify sorted unique physical pages that must contain at least one supported table. Validate that expectation against the assembled native and OCR result. A missing or unsafe table on a declared page produces `table_required` and `table_structure_uncertain`. Preserve text, existing tables, OCR observations, and page references. Usable evidence with that gap is partial. A successful terminal job may carry a partial result. The job state describes execution, while the extraction result describes available evidence.

Keep expectation-free configuration serialization byte-compatible after canonicalization. A populated expectation changes the configuration fingerprint. Corrections use new processing requests and immutable attempt IDs. Historical result codes still deserialize.

Emit distinct `ocr_page_limit` and `ocr_slot_busy` codes. A retry requires a transient failure such as slot contention, artifact unavailability, or an expired lease. Fixed limits do not retry under the same configuration. A partial fixed-budget result closes with its evidence intact. A wholly failed result receives the resource failure code. Missing executable or language data produces an explicit, nonretryable configuration failure, even when native blocks survive. Existing retry scheduling and exhaustion limits remain authoritative.

Future internal consumers must identify the selected run and applicable version. Reject failed, unselected, mismatched and out-of-scope runs. Review is mandatory for partial or uncertain evidence. Review keeps its flags and permits limited internal use. It grants no structured table eligibility when the evidence remains uncertain. Authorization and redistribution are separate decisions.

## Alternatives and consequences

A general detector could find additional grids but would introduce false associations in numbered prose and increase scope. Trusted expectations are conservative and auditable. They can miss undesignated tables or a second missing table on a page with one supported table. Incorrect page declarations can trigger a false review. A page expectation does not validate numeric values or prove table cell accuracy.

Reinterpreting stored outcomes would erase audit history. Preserve historical failures and compare new runs separately. Open risks include borderless, spanning and scanned tables, unapproved sources, and independent accuracy. See the [hardening validation](../../reports/document-intelligence-hardening-validation.md).
