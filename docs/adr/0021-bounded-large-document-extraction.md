# ADR 0021 — Bounded native PDF extraction for reviewed originals

## Context

The 213-page SBP full report exceeded the ordinary 100-page intake ceiling. The 39-page Banks chapter reached 100,861 pdfplumber layout elements by page 20 and also timed out under load. Raising the ordinary caps would affect every intake. The verified publisher originals are immutable.

## Decision

Process contiguous five-page ranges directly from the verified original. A trusted local evaluator checks the version-bound approval and receipt and supplies an exact version, SHA-256 and inspected physical page count to the ingestion processor. A job explicitly requests `reviewed-native-ranges-v1` with one durable attempt. A job without an exact trusted match fails closed. Ordinary ingestion has no reviewed allowlist. The profile supports native extraction. It marks pages requiring OCR for review and never dispatches OCR within this profile.

Run one isolated Python subprocess per range, serially. The parent verifies the original SHA-256 and the child rechecks it before parsing. Both platforms retain a 15-second batch deadline. The 420-second extraction allowance reserves the last 15 seconds for reconciliation. The parent checks that deadline between pages and rejects any result assembled after it. Linux applies a 768 MiB address-space limit. Windows applies a 768 MiB process commit limit through a Job Object and fails closed if it cannot apply the limit. The worker environment excludes application settings and credentials. The parser interprets PDF page content and ignores active actions. [Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) · [Windows process memory limit](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information)

See the extraction architecture for the remaining resource caps. Count layout objects per page before text and table work. The parser must first materialize each page to count its elements. Record any observed crossing and withhold the affected page. Charge the full reserved batch allowance when the result cannot account for the work. Reconcile the exact ordered page inventory before publishing anything. Unavailable ranges become failed page assessments with explicit limits. Document-wide running-header and section analysis follows reconciliation. Reset section carry at an unresolved page. Retain structural candidates as uncertain when page-local analysis cannot establish continuation and qualification relationships.

## Alternatives

- Reuse the ordinary parser with a larger single-run budget. One expensive page could consume the deadline and discard all evidence.
- Rewrite subsets into temporary PDFs. Rewriting adds another parser and requires proving that labels, geometry, text, layout and original page mapping survive.
- Keep resumable batches in PostgreSQL. The pilot needs one bounded attempt and sealed reconciliation. There is no durable range state. A worker crash closes through the existing lease and attempt handling.

## Storage and consequences

Migration `0006_reviewed_pdf_ranges` raises the physical page inventory ceiling to 240. An ordinary extraction run still has a 100-page constraint. The existing foreign keys, sealed runs, job fencing and idempotent transactional finalization remain in place. A downgrade rejects existing ranges beyond 100 pages without removing their evidence. Reopening the page tree incurs repeated initialization cost. Benchmark results and evidence limitations are recorded separately. [Extraction architecture](../architecture/06-pdf-extraction-pipeline.md) · [Task 401C-R evaluation](../../reports/large-financial-document-extraction.md)
