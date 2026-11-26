# ADR 0007 — Offline OCR strategy

**Status:** Accepted (Phase 2, Task 203)

## Context

The native pipeline identifies pages containing substantial rasters and preserves digital text and ruled tables. Raster text needs separate recognition, physical page attribution and usable bounds. Mixed pages can contain an existing text layer, so assembly must preserve reliable native evidence.

## Decision

Run the local Tesseract executable against bounded grayscale page renders from the existing PDFium dependency. Use TSV word coordinates to assemble lines. Keep every accepted observation, including lines suppressed during mixed-page assembly. Keep native blocks and tables unchanged. Preserve an explicit OCR status and leave confidence unknown because the engine's word scores are uncalibrated. Ship English only for recognition. System and model installation happen before execution.

Use the existing verified-byte PDF interface, an isolated renderer, an independently timed OCR subprocess and an operator-controlled absolute executable path. The native-only entry point remains available. Supply the Tesseract and language-pack paths through operating-system variables. Mandatory CI runs the OCR benchmark in the application container with networking disabled and fails when setup or core corpus gates fail.

Tesseract and its fast English language data use Apache-2.0. Keep the included engine, language-package and transitive dependency notices with distributed images. Rendering uses existing PDFium and Pillow distributions and retains their notices. [Tesseract license](https://github.com/tesseract-ocr/tesseract/blob/5.3.0/LICENSE) · [Fast data license](https://github.com/tesseract-ocr/tessdata_fast/blob/4.1.0/LICENSE) · [PDFium wrapper licensing](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing)

## Alternatives and consequences

- GNU Ocrad is a smaller CPU-only offline baseline with Latin-script recognition. Compare its UTF-8 text mode against Tesseract on the same page images. The project does not distribute Ocrad. Its upstream distribution uses the GNU GPL. [GNU Ocrad](https://www.gnu.org/software/ocrad/)
- Neural OCR was deferred. This task requires a small offline installation and geometry on an English starter corpus. A later language or layout benchmark can justify larger models.
- Native-only extraction remains the first stage and needs no engine configuration. Missing OCR prerequisites yield typed page errors when raster recognition is required.

The container grows because it ships a system engine and runtime libraries. The single-threaded OCR subprocess and pixel ceilings support controlled corpus processing. Windows still needs a host-level memory and security boundary for hostile production input. See the [measured comparison](../../reports/ocr-extraction-evaluation.md).
