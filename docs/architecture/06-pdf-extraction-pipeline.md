# Native PDF extraction pipeline

[ADR 0006](../adr/0006-native-pdf-extraction-strategy.md) records the parser decision. The pipeline consumes a Task 201 accepted or duplicate manifest and a byte snapshot supplied by trusted application code. It preserves the version identity, physical pages, raw parser text, layout blocks, tables, review signals, and stable errors. Its entry point is `bankintel.documents.pdf.extract_pdf`.

## Reviewed large-document profile

An internal evaluator can bind `reviewed-native-ranges-v1` to an approved version, original SHA-256 and independently inspected physical page count. A worker with this exact trusted binding dispatches at most 48 serial five-page ranges. It uses the original PDF bytes and original physical page ordinals. The final range can be shorter. Ordinary intake retains its limits.

The profile caps originals at 20 MiB and 240 pages. The caps are 12,000 parser elements per page, 55,000 per batch, 1.4 million charged elements across the document, 15 seconds per child, 4 MiB per batch response and 24 MiB in combined response bytes. The overall extraction deadline is 420 seconds, including a 15-second reserve for reconciliation. Child timeout enforcement is process-based. The parent checks the same deadline between pages during reconciliation. Linux child address space and Windows child memory commitment are capped at 768 MiB. The existing storage boundary publishes one reconciled result with the same run and version identities. A range with missing or duplicate page numbers fails closed. An unsuccessful range produces explicit assessments for its intended pages. The profile preserves OCR routing signals and page-local evidence while keeping financial table continuations and qualifications subject to review. [ADR 0021](../adr/0021-bounded-large-document-extraction.md)

## Boundary and resource controls

1. Validate the manifest and initial file with the [intake evaluator](05-document-ingestion-contracts.md). Read or retain a trusted immutable snapshot for extraction. The extraction entry point checks declared PDF media, file size, and the snapshot SHA-256. It passes the verified bytes to the child over standard input without reopening the manifest path.
2. Start an isolated interpreter process with a small OS environment allowlist and suppressed diagnostics. Check the PDF header and terminal cross-reference envelope, open the PDF, reject encryption, and enumerate physical pages up to the limit plus one. The header and trailer heuristics intentionally reject inputs that need file repair. They do not certify conformance to every PDF grammar.
3. Inspect one page at a time. Preserve other pages when a page raises an ordinary native extraction error. Budget failures stop the document. Return validated JSON using the Task 201 extraction result, with the version rechecked by the parent. The API returns fixed codes without exception details.

| Limit | Default | Enforcement |
| --- | --- | --- |
| PDF bytes | 20 MiB | Checked before hashing or starting the worker, with a bounded worker input read |
| Physical pages | 100 | Stop page-tree iteration after 101 observed pages |
| Parsed objects | 12,000 per page, 100,000 per file | Check counts after the layout interpreter materializes a page |
| Worker wall time | 15 seconds | Parent stops the worker on timeout |
| Linux worker address space | 768 MiB | Set `RLIMIT_AS` before parsing |

Caller-provided limits may tighten file, page, aggregate object, and wall-time budgets. PDF inflation and object traversal begin inside the subprocess before the object count is available. PDF tree traversal and table finding can still consume meaningful CPU or memory until bounded. Windows lacks the Linux address-space cap, and the worker retains ambient filesystem and network privileges of the host account. This boundary is suitable for controlled corpus testing. Hostile production processing needs stronger OS isolation and concurrency limits.

The pipeline reads internal PDF streams without rendering pages, following URLs, running actions or JavaScript, or opening attachments. Catalog indicators such as actions, name trees, forms, and optional-content groups, or page annotations, raise a quality flag. This is a conservative marker check. It does not enumerate every compound or unsupported feature. Treat extracted words and cell contents as untrusted evidence.

## Layout and tables

Physical references are 1-based in file order. Preserve an explicit PDF page label separately and keep printed text such as `Printed page 10` intact in the blocks. Bounding regions use normalized coordinates measured from the top-left of the physical page box.

Keep the parser's page text in `PageAssessment.raw_text`. Layout blocks group words into horizontal bands and retain their spelling, case, symbols, and punctuation. Join close, similarly styled paragraph lines with a newline. A consistent gutter and at least two aligned left/right rows support column-major ordering. Ambiguous splits retain top-to-bottom order and raise a layout flag. Repeated edge text is flagged across physical pages and preserved. Page-number pattern matching affects only repeated-footer recognition.

Use large bold styling for headings, number depth for subsection nesting, and carry the section path across pages. Preserve recognized list prefixes and retain a readable heading as evidence when its depth is uncertain. Running headers and footers do not change the section path.

Represent rectangular ruled tables in physical row and column order. A bold first row can mark a header. Preserve empty and textual cells, including negative signs, parenthesized negatives, currency and decimal punctuation. Label incomplete grids as uncertain. Preserve a uniquely matched nearby asterisk note in the corresponding table and as its own source block. Style, region, or note association can be uncertain in more complex documents. Preserve raw text for review. The pipeline performs no numeric interpretation.

## Page assessment and OCR handoff

| Page assessment | Evidence and disposition |
| --- | --- |
| `native_text` | Usable native text without a qualifying raster region |
| `blank` | No text or recognized page drawing objects. A blank-only document has `no_content`. |
| `image_only` | A raster region covers at least 25% of the page and there is no usable native text. Mark OCR required. |
| `mixed_content` | A qualifying raster region and native text are both present. Preserve native text and mark OCR required. |
| `native_failure` | Parser or layout failure on one page. Return a page-specific error and preserve other pages. |
| `review_required` | Drawing objects or other ambiguous evidence with no usable extraction. Send for review. |

The raster threshold evaluates single-image area. Scattered image tiles, logos, invisible text layers, or background artwork require wider evaluation. A little native text is sufficient for a native outcome when other signals are absent. The OCR handoff consists of version identity, one-based physical page number, page assessment and `ocr_required` flag. It performs no OCR.

Optional page assessments, document quality flags, and table footnotes default to empty. Existing serialized Task 201 results continue to validate. Confidence remains unknown for every native block. See the [benchmark and measured results](../../reports/native-pdf-extraction-evaluation.md).
