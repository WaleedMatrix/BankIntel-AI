
# Real-world document evaluation

Task 206 results below are historical. Compare them with the [Task 207 rerun](document-intelligence-hardening-validation.md). The [24-page human-review worksheet](public-document-human-review.csv) lists the original sample and leaves reference fields pending.

On 27 November 2026 the corpus screen identified 13 official-source candidates. Six U.S. regulator documents were acquired for isolated local evaluation under the publisher policies below. Seven Pakistani candidates remain excluded pending local-use review or access verification. The measured cohort covers the existing English pipeline and provides no Pakistani accuracy estimate.

## Acquisition and rights

For the Federal Reserve cohort, the Board's copyright policy identifies Board website information as public domain unless indicated otherwise and addresses third-party content and seals separately. For the historical cohort, the FDIC Archive identifies U.S. government-created material on the archive as public domain. The reviewed files are agency-authored official material. The originals were analyzed locally without publishing official seals, third-party material, screenshots, PDFs or extracts. The evaluation references serve as local screening evidence. All accepted manifests retain `public` access and `unreviewed` redistribution status. The catalog denied redistribution for all six. [Federal Reserve Board disclaimer](https://www.federalreserve.gov/disclaimer.htm) · [FDIC Archive content and copyright](https://archive.fdic.gov/Content%20and%20Copyright).

The [machine-readable corpus manifest](public-document-corpus.json) pins each exact URL, retrieval timestamp in UTC, SHA-256, source and date states. Lengths and physical page counts below describe the unmodified acquired originals. The evaluation independently counted pages with PDFium. No excerpts were submitted.

| ID | Official title and publisher | Selection rationale | Published / effective | Bytes / physical pages | Publisher links |
| --- | --- | --- | --- | ---: | --- |
| `fed-credit` | Interagency Guidance on Credit Risk Review Systems, Federal Reserve Board and FDIC, NCUA, OCC | Letter plus attached regulatory headings, nested content, footnotes and reset printed numbering | 2020-05-08 / unknown | 272,231 / 10 | [Letter](https://www.federalreserve.gov/supervisionreg/srletters/SR2013.htm) · [PDF](https://www.federalreserve.gov/supervisionreg/srletters/SR2013.pdf) |
| `fed-resilience` | Sound Practices to Strengthen Operational Resilience, Federal Reserve Board, FDIC and OCC | Revised attachment with numbered sections, lists, appendix and footnotes | 2026-06-02 revision / unknown | 271,100 / 14 | [Letter](https://www.federalreserve.gov/supervisionreg/srletters/sr2024.htm) · [PDF](https://www.federalreserve.gov/supervisionreg/srletters/SR2024a1.pdf) |
| `fed-model` | Revised Guidance on Model Risk Management, Federal Reserve Board, FDIC and OCC. The PDF heading is Supervisory Guidance on Model Risk Management. | Section and subsection hierarchy, typographic emphasis and footnotes | 2026-04-17 / unknown | 212,935 / 12 | [Letter](https://www.federalreserve.gov/supervisionreg/srletters/SR2602.htm) · [PDF](https://www.federalreserve.gov/supervisionreg/srletters/sr2602a1.pdf) |
| `fed-h8` | Assets and Liabilities of Commercial Banks in the United States – H.8, Federal Reserve Board | Dense financial tables, numeric columns, and continuation pages | 2026-01-16 / inapplicable | 187,603 / 23 | [Release](https://www.federalreserve.gov/releases/h8/20260116/) · [PDF](https://www.federalreserve.gov/releases/h8/20260116/h8.pdf) |
| `fdic-1933` | 1933 Report of Operations, FDIC | Historic scan with searchable text, printed labels and statistical exhibits | 1934-03-31 / inapplicable | 1,264,800 / 13 | [Archive](https://archive.fdic.gov/view/fdic/253) · [PDF](https://archive.fdic.gov/view/fdic/253/fdic_253_DS1.pdf) |
| `fdic-1934` | 1934 Annual Report, FDIC | Historic scan with table-heavy pages and a deliberate over-limit whole-file case | Unknown / inapplicable | 8,468,829 / 288 | [Archive](https://archive.fdic.gov/view/fdic/250) · [PDF](https://archive.fdic.gov/view/fdic/250/fdic_250_DS1.pdf) |

The `fdic-1934` archive release date precedes the period end printed on the cover, so publication stays unknown. The first download timed out after 4,476,437 of 8,468,829 bytes. A full retry matched the archive's published SHA-512 before the SHA-256 and retrieval time were recorded. The incomplete byte stream was excluded.

## Pakistani candidates excluded from the run

These are Public candidates based on source publication. Local evaluation rights and redistribution remain unreviewed. No local acquisition timestamp, SHA-256, measured size or page count exists for these candidates. Where an official index has a date distinct from publication, it is identified as such. Dates not shown are unknown.

| Candidate and originating institution | Known publication or effective date | Selection rationale and source status | Publisher links |
| --- | --- | --- | --- |
| Business Conduct and Fair Treatment of Consumers Regulatory Framework (BC&FRF), State Bank of Pakistan | Circular 2025-10-17. Applicability differs by audience and provision. The circular names 2026-01-01 for EMIs and Pillar 1 of Part II. | Hierarchy and conditional effective dates. The publisher's PDF-labelled link returned HTML to the source verifier. | [Circular](https://www.sbp.org.pk/circulars/bprd-circular-no-04-of-2025) · [Publisher attachment link](https://www.sbp.org.pk/assets/document/BPRD-2025-C4-BCFRF.pdf) |
| Revised Prudential Regulations for Small and Medium Enterprise Financing, State Bank of Pakistan | Circular 2025-11-06, stated effective 2026-01-01 for that edition | Edition and effective dates. The archive listed a PDF link whose response timed out. | [Circular](https://www.sbp.org.pk/circulars/shsfd-circular-no-05-of-2025) · [Archive index](https://archive.sbp.org.pk/publications/prudential/index.htm) · [Listed PDF](https://archive.sbp.org.pk/publications/prudential/SME-PRs-Updtd-Jan-2025.pdf) |
| Prudential Regulations for Microfinance Banks, State Bank of Pakistan | May 2025 edition. Effective dates unknown. | Long-form numbered rules and annexes. Publisher index and PDF verified. | [Index](https://archive.sbp.org.pk/publications/prudential/index.htm) · [PDF](https://archive.sbp.org.pk/publications/prudential/PRs-Microfinance-Banks-2025.pdf) |
| National Risk Assessment Guidelines on Reporting of STR, Financial Monitoring Unit | Unknown | Short guidance and mixed layout. Publisher index and PDF verified. | [Guidelines index](https://www.fmu.gov.pk/fmu-regulations-guidelines/) · [PDF](https://www.fmu.gov.pk/docs/2024/National-Risk-Assessment-Guidelines-Reporting-STRs.pdf) |
| Guidance Notes to Reporting Entities for Filling STR Form, Financial Monitoring Unit | Unknown | Tabular field definitions. Candidate is guidance only. | [Reporting resources](https://www.fmu.gov.pk/reporting-forms/) · [Publisher PDF](https://www.fmu.gov.pk/docs/STR_Guidance_Notes.pdf) |
| HBL Annual Report 2024, Habib Bank Limited | 2024 reporting period. Publication and effective dates unknown. | Commercial financial statements and notes. The investor index returned HTTP 403 to the verifier. | [Investor index](https://www.hbl.com/investor-relations/annual-accounts) · [Publisher PDF](https://www.hbl.com/assets/documents/Annual_Report_2024.pdf) |
| MCB Annual Report 2024, MCB Bank Limited | 2024 reporting period. Publication and effective dates unknown. | Commercial financial statements and notes. Official index verified. Its PDF link returned HTTP 403. | [Financial reports](https://revampurdu.mcb.com.pk/investor-relations/investor-information/financial-reports) · [Listed PDF](https://www.mcb.com.pk/assets/documents/MCB-Anual-Report-2024.pdf) |

## Executed ingestion

Each approved original entered a fresh migrated PostgreSQL catalog and a non-root Linux worker on a Docker network with external access disabled. The input mount was read-only. The application used a temporary private root and stock limits. The evaluator registered each source, validated the manifest, published the verified original, submitted and replayed the request, ran one worker slot, and reconstructed the version, run and attempt history in separate database sessions. The evaluator checked original bytes again and replayed terminal submission. The 20 MiB, 100-page and English OCR budgets were preserved.

All six submissions reached a terminal state. The four Federal Reserve jobs completed, three with partial extraction. The two FDIC jobs failed, including one whose last extraction retained useful partial evidence. Five of six job outcomes matched the predeclared job expectation. All six originals passed byte verification and six terminal runs were reconstructed. There were two retries on the 1933 report, two earlier sealed extraction runs, and zero lost jobs, duplicate jobs, duplicate versions or duplicate final results.

Native counts are pages with nonblank native text. OCR-routed pages may also contain native text. Review counts use the parser's review classification or layout-uncertain flag. A zero count on an unassessed file means the parser examined none of its pages. Timing is the last extraction attempt measured from claim to result.

| ID | Job / extraction | Physical / assessed | Native / OCR routed / OCR recognized | Blank / review | Blocks / tables | Warnings or limits | Attempts / last seconds |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| `fed-credit` | completed / partial | 10 / 10 | 10 / 0 / 0 | 0 / 0 | 170 / 0 | `unsupported_layout` ×8 | 1 / 9.159345 |
| `fed-resilience` | completed / partial | 14 / 14 | 14 / 0 / 0 | 0 / 0 | 231 / 0 | `unsupported_layout` ×5 | 1 / 8.455125 |
| `fed-model` | completed / partial | 12 / 12 | 12 / 0 / 0 | 0 / 0 | 269 / 0 | `unsupported_layout` ×2 | 1 / 4.026017 |
| `fed-h8` | completed / complete | 23 / 23 | 23 / 0 / 0 | 0 / 0 | 961 / 0 | `unsupported_feature` flag, zero structured tables | 1 / 8.104438 |
| `fdic-1933` | failed / partial | 13 / 13 | 13 / 13 / 7 | 0 / 10 | 848 / 0 | `ocr_conflict` ×7, `ocr_task_limit` ×5, `ocr_timeout` ×1 | 3 / 50.651909 |
| `fdic-1934` | failed / failed | 288 / 0 | 0 / 0 / 0 | 0 / 0 | 0 / 0 | `page_limit` | 1 / 1.797360 |

H.8 is a verified feature gap. The completed result contained text blocks without structured tables even though the source visibly contains large numeric tables. Do not use this status as evidence of cell or column integrity. The historical 1933 report exhibited both raster and text-layer evidence. All 13 pages routed, but the configured OCR cap covers at most eight. The same `ocr_task_limit` code covers the per-document cap and transient slot contention. The ingestion classifier retries that code, so the budget violation consumed all three attempts. This explains the unexpected job failure with retained partial evidence. The 1934 failure correctly applied the 100-page cap before page assessments.

## Visual triage and annotation limits

An assistant reviewed 24 physical pages rendered directly from the original PDFs. The sample included `fed-credit` (1, 2, 3, 5), `fed-resilience` (1, 3, 6, 9, 13), `fed-model` (1, 4, 6, 9), `fed-h8` (1, 2, 5, 9, 20), `fdic-1933` (1, 2, 9, 12), and `fdic-1934` (1, 25). It covered native paragraphs, nested headings and lists, footnotes, multi-column numeric tables, scanned pages, and printed page numbers that differ from physical positions. Multi-column prose and Pakistani layouts lack a screened sample.

Human-verified annotation coverage is **0/24** screened pages. Text completeness, character and word errors, physical block-reference accuracy, heading paths, reading order, table cell accuracy, OCR routing accuracy and native/OCR preservation accuracy remain pending. The observed issue counts and the 6/6 artifact checks measure runtime behavior. They are separate from quality accuracy. A reviewer should transcribe passage samples from the rendered source independently, label expected page anchors, heading paths, table coordinates and route decisions, and compare those labels against each specific run. Keep the transcripts and image references in approved private storage.
