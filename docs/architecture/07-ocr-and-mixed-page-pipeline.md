# OCR and mixed-page pipeline

Call `bankintel.documents.ocr.extract_with_ocr(intake, content, config=...)` with the accepted manifest and immutable bytes. The existing native extractor verifies declared media, SHA-256, file size, PDF envelope and page budget. It supplies the physical pages selected for OCR. Native-only calls retain the Task 202 behavior.

## Recognition

The OCR boundary starts a dedicated PDFium subprocess per selected page and renders a grayscale PNG in memory. The renderer uses the physical orientation specified by the PDF and omits annotations and form drawing. Entirely white rasters return an explicit blank assessment. The adapter sends the image to Tesseract over standard input and parses TSV observations without temporary document files. Word rectangles are combined into normalized top-left line regions. The output carries page, method, recognized text and unknown calibrated confidence.

`PageAssessment.ocr_required` is the original routing evidence. Its optional `ocr` record reports recognized, blank or failed and retains the observed OCR blocks. This is additive to older results. Native page raw text stays separate. No text comes from OCR confidence scoring or from guessed headings. PDF and OCR text remain untrusted evidence.

## Merge and table integrity

Keep native blocks in their original order and append additional OCR lines within each physical page. Mixed ordering is flagged when both methods contribute. Section paths belong to native evidence. OCR lines have empty paths until section membership can be established. Canonical matching for deduplication collapses whitespace, applies Unicode NFC and ignores case. It retains punctuation and numeric signs. Duplicate or conflicting candidates are assessed only when their geometry substantially overlaps existing evidence. Matching lines yield to the original block. Conflicts remain in the page observations and raise a partial-result error. Native tables and their values retain precedence.

Scanned tables return recognized text and preserve number spellings as emitted. Repeated decimal-looking lines flag possible table structure. No OCR cell or column assignment is emitted. A reviewer can compare the geometry and raw observations. Large raster tiles, hidden text layers and graphic backgrounds can still mislead native routing. Recognition on small type, skew or damaged scans can introduce character errors.

## Bounds and failure semantics

| Boundary | Default |
| --- | --- |
| Native input | 20 MiB, at most 100 physical pages and 15 seconds for the native subprocess |
| OCR dimensions | At most 180 DPI, 3,000 pixels per side and 4 million pixels per page |
| OCR workload | Eight selected pages per document, two simultaneous OCR calls per Python process, sequential page execution per call |
| Timing | 12 seconds per page and 45 seconds total for OCR after native recognition |
| OCR evidence | At most 1 MB of accepted TSV, 2,000 words and 512 lines per page |
| Linux address space | Renderer capped at 768 MiB or a stricter inherited limit. Tesseract uses the 768 MiB cap where `/usr/bin/prlimit` is available. |

Timeout terminates the direct child and waits for cleanup. The code uses fixed commands and passes no application credentials. Standard error is discarded and runtime failures return stable codes. Native and recognized content remain in the returned evidence only. The renderer and engine run with host-account permissions on both platforms. Windows has a wall limit and application budgets without an OS memory ceiling. The Linux cap still allows bounded work before the decoded image size is known. Stream size checks apply to accepted subprocess output after capture. Use host-level restrictions and workload isolation before handling hostile inputs.

Unavailable configuration, language data, failed render or recognition, resource limits and partial page results have distinct dispositions. If some pages succeed, preserve their evidence and report the outstanding pages. A blank-only file yields `no_content`. An unflagged native-only file can complete with an unconfigured engine. Use the [local runbook](../runbooks/local-development.md) for setup and the [evaluation](../../reports/ocr-extraction-evaluation.md) for evidence.
