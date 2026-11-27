# ADR 0006 — Native PDF extraction strategy

**Status:** Accepted (Phase 2, Task 202)

## Context

Banking evidence must retain physical page provenance, reading order, original text, and cell text. Native PDFs vary in drawing order, typography, and availability of a text layer. Task 201 already defines document identity, byte integrity, and a typed extraction result.

## Decision

Use pdfplumber 0.11.11 with its pdfminer.six 20260107 dependency. pdfplumber exposes glyph geometry, images, and ruling-based table candidates. Use the pdfminer page iterator to stop after the configured page limit plus one rather than materializing the entire page list. Normalize parser geometry and infer structure in project-owned code. Apply page and document assessments additively to the existing extraction schema. Preserve extracted page text and use `null` for uncalibrated confidence.

Run parsing in a short-lived process with a wall timeout, an input cap, page and object budgets, and a Linux address-space limit. The caller supplies an immutable local byte snapshot and the parent verifies its SHA-256 against the accepted manifest. Use an explicit OCR handoff for substantial raster evidence. OCR execution belongs to a later task.

pdfplumber and pdfminer.six are MIT-licensed. Keep license notices and the notices for their transitive distributions, including the PDFium binary supplied by pypdfium2, with redistributed artifacts. Review bundled native dependencies separately from Python advisory scans. [pdfplumber license](https://github.com/jsvine/pdfplumber/blob/stable/LICENSE.txt) · [pdfminer.six license](https://github.com/pdfminer/pdfminer.six/blob/master/LICENSE) · [pypdfium2 licensing](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing)

## Alternatives and consequences

| Alternative | Evidence and disposition |
| --- | --- |
| pypdf 7.2.0 | BSD-3-Clause. Lower observed parser latency and Python allocations, with readable text for the starter documents. The tested layout API interleaved columns and supplied no structured table or glyph regions. Adding table and glyph reconstruction would enlarge this task. |
| pdfminer.six alone | Already used underneath pdfplumber. Its layout primitives would require implementing and validating ruled table detection locally. |
| Model-based extraction | Deferred. The starter evidence can be processed without model weights or acquisition. A later representative corpus may justify revisiting this decision. |

The baseline is limited to supported horizontal digital text and ruled grids. Recovery of arbitrary reading order, borderless or spanning tables, and embedded scanned content requires wider evidence and additional logic. Parser isolation limits specific failure modes while the subprocess retains host-user privileges. The Windows worker has a wall timeout and application budgets. A Windows OS memory cap and a hardened hostile-input sandbox remain open.

See the [evaluation report](../../reports/native-pdf-extraction-evaluation.md) for the measured alternatives and benchmark. [pypdf license](https://github.com/py-pdf/pypdf/blob/7.2.0/LICENSE) · [pypdf extraction documentation](https://pypdf.readthedocs.io/en/stable/user/extract-text.html) · [pdfplumber extraction documentation](https://github.com/jsvine/pdfplumber#extracting-tables)
