# Task 401C SBP acquisition pilot proposal

The expanded operator authorization superseded this proposal. The text below records the earlier gate. [Executed research batch](sbp-401c-research-batch.md)

Task 401C is at the operator approval gate. Twelve candidates were scoped. The proposal requests one conditional capture attempt for the exact FSAFS archive workbook. Two EasyData series have a documented research-use basis and need exact export bindings. Nine other artifacts await source-use clarification. Operator approval has not been recorded. The metadata investigation used publisher listings and response headers. No original was saved or admitted. All approval, capture, SHA-256 receipt, extraction run, real observation, independently judged span and real retrieval denominators are zero.

## Permission review on 30 November 2026

| Source and scope | Evidence and disposition |
| --- | --- |
| EasyData policy target rate `SBPOL0030` and monthly average PKR per USD `E00220` | The indexed official Help describes CSV downloads in Q9, attributed research use in Q14 and team sharing in Q16. It discourages commercial use without source authorization. Q14 says, “Users can use the data for their research work mentioning the data source.” Direct Help replay returned HTTP 403. The review relied on the indexed publisher text. Both entries identify SBP series published through EasyData. Specific export URLs, selected ranges and any export-time terms still need verification. [Indexed Help](https://easydata.sbp.org.pk/apex/f?p=10%3A10%3A16769607972284%3A%3ANO%3A%3A%3A) · [Public portal](https://easydata.sbp.org.pk/apex/f?p=10%3A1%3A0%3A) |
| FSAFS 2011–2023 archive workbook | The SBP archive lists the XLSX with the 2023 Financial Sector release. The companion `2023-Annual` disclaimer at the workbook's publication path describes public-interest publication to support research and notes that the analysis uses secondary financial-company data. Direct replay of that disclaimer timed out. Its indexed text and the earlier SBP series disclaimer support proposing private, attributed research limited to the published numeric tables. The proposal requires a valid XLSX response. It provides no authority to redistribute the original or reuse underlying company reports. [Archive listing](https://archive.sbp.org.pk/reports/annual/FSAFS/2023/2023.htm) · [Companion disclaimer](https://www.sbp.org.pk/reports/annual/FSAFS/2023-Annual/Disclaimer.pdf) · [Earlier series disclaimer](https://www.sbp.org.pk/reports/annual/FSAFS/2023/Disclaimer.pdf) |
| FSAFS 2021–2025 workbook | The archive lists the later workbook. The reviewed 2023 disclaimer is specific evidence for the 2023 release and does not settle the exact newer workbook's local-use terms. [Archive listing](https://archive.sbp.org.pk/reports/annual/FSAFS/2023/2023.htm) |
| Regulatory, quarterly and FSR PDFs | Official indexes establish issuer and version leads. The reviewed SBP site disclaimer and publisher listings did not establish private analytical use for these exact PDFs. EasyData Help applies to its own dataset workflow. [SBP disclaimer](https://www.sbp.org.pk/our-operations/disclaimer) · [Prudential index](https://archive.sbp.org.pk/publications/prudential/index.htm) · [Quarterly index](https://www.sbp.org.pk/economic-data/fsi-and-quarterly-compendium-of-the-banking-system) · [FSR archive](https://archive.sbp.org.pk/FSR/FSR.htm) |

All ten direct artifact URLs returned HTTP 403 with HTML headers from the workspace HEAD probe. The probe had redirects disabled and read no response body. This records access through the current environment. It does not resolve what the publisher might serve to a permitted capture or establish artifact size. The SBP prudential index advertises the two approximate sizes shown below. Capture remains subject to standard origin, MIME, format and 20 MiB checks.

## Scoped candidate inventory

SBP is the issuer for every row. Inventory identities use `source_id/document_key/version_key`. For every row the proposal limits use to attributable private research and holds originals and derivatives from redistribution, publication, commercial use and external model transmission. Local embeddings require a separate affirmative decision. Publication dates apply only where known. None of the edition labels establish present regulatory applicability.

| ID | Exact inventory identity | Title and publisher link | Version, period and estimated size | Proposed local processing and gate |
| --- | --- | --- | --- | --- |
| P01 | `sbp-archive/corporate-prudential/2024-06` | [Prudential Regulations for Corporate/Commercial Banking (Updated till June 2024)](https://archive.sbp.org.pk/publications/prudential/PRs-IPF-June-24.pdf) | Consolidated through June 2024. ~600 KB | PDF evidence. Clarify source terms and provision dates. |
| P02 | `sbp-archive/sme-prudential/effective-2026-01` | [Prudential Regulations for SME Financing](https://archive.sbp.org.pk/publications/prudential/SME-PRs-Updtd-Jan-2025.pdf) | Publisher lists effective 1 January 2026. ~788 KB | Historic PDF evidence. Clarify source terms and verify the served edition. |
| P03 | `sbp/sme-prudential/2026-07` | [Prudential Regulations for SME Financing (Updated till July 16, 2026)](https://www.sbp.org.pk/publications/prudential/SME-PRs-Updtd-Jan-2025.pdf) | 16 July 2026 consolidation. Size unknown | PDF and amendment evidence. Clarify source terms and confirm exact edition. |
| P04 | `sbp/corporate-governance-framework/publisher-listing-1` | [Corporate Governance Regulatory Framework](https://www.sbp.org.pk/assets/documents/circulars/BPRD-2021-C5-Annex-A.pdf) | Framework attached to BPRD 05 of 2021, 22 November 2021. Size unknown | PDF and G-4/G-14 evidence. Clarify source terms. |
| P05 | `sbp/quarterly-compendium-2026-09/publisher-listing-1` | [Quarterly Compendium: Statistics of the Banking System](https://www.sbp.org.pk/assets/document/QC-_Sep-26.pdf) | September 2026 reporting edition. Size unknown | PDF financial evidence with period and population checks. Clarify source terms. |
| P06 | `sbp/quarterly-compendium-2025-12/publisher-listing-1` | [Quarterly Compendium: Statistics of the Banking System](https://www.sbp.org.pk/assets/document/QC-_Dec-25.pdf) | December 2025 reporting edition. Size unknown | PDF financial evidence. Check comparability before comparing periods. Clarify source terms. |
| P07 | `sbp-archive/fsr-2025-pilot-chapter/publisher-listing-1` | [Financial Stability Review 2025 — The Overview](https://archive.sbp.org.pk/FSR/2025/8.The%20Overview.pdf) | 2025 report chapter. Size unknown | PDF structure, sources and qualified tables. Clarify source terms. |
| P08 | `sbp-archive/fsr-2023-pilot-chapter/publisher-listing-1` | [Financial Stability Review 2023 — The Banking Sector](https://archive.sbp.org.pk/FSR/2023/Chapter-3.pdf) | 2023 report chapter. Size unknown | PDF structure and sector qualifications. Clarify source terms. |
| P09 | `sbp/fsafs-archive-2023/publisher-listing-1` | [Financial Statements Analysis of Financial Sectors, 2011–2023](https://www.sbp.org.pk/reports/annual/FSAFS/2023-Annual/DataTable/FSA_F_Archive_11_23.xlsx) | 2011–2023 historical workbook. Size unknown | Conditional operator approval requested. Private original, source-coordinate mapping and published numeric data checks. Reject HTTP 403, HTML or invalid/oversized XLSX. |
| P10 | `sbp-archive/fsafs-2025/publisher-listing-1` | [Financial Statements Analysis of Financial Sectors, 2021–2025](https://archive.sbp.org.pk/reports/annual/FSAFS/2025/Flag_A_FSA_F_2025.xlsx) | 2021–2025 workbook. Size unknown | Structured financial evidence. Confirm terms for this release. |
| P11 | `sbp-easydata/easydata-policy-target/publisher-listing-1` | [State Bank of Pakistan’s Policy (Target) Rate](https://easydata.sbp.org.pk/apex/f?p=10%3A1%3A0%3A), code `SBPOL0030` | As-needed percentage series. Proposed range November 2021 through the indexed April 2026 endpoint. Size unknown. | CSV phase. Publisher listing only. Exact authorized HTTPS export URL and actual observation dates pending. |
| P12 | `sbp-easydata/easydata-pkr-usd-average/publisher-listing-1` | [Average Exchange rate of Pak Rupees per U.S. Dollar](https://easydata.sbp.org.pk/apex/f?p=10%3A1%3A0%3A), code `E00220` | Monthly average. Proposed range September 2021 to August 2026 on the reviewed listing. Size unknown. | CSV phase. Publisher listing only. Exact authorized HTTPS export URL and actual observation dates pending. |

The official SME July 2026 amendment and governance G-4 and G-14 circulars remain provision-level metadata evidence. The inventory records three confirmed amendment relationships and five unresolved relationships. The exact circulars currently serve HTML references and the intake does not accept HTML as a PDF. Their publication dates and metadata do not establish replacement of an entire regulation. [July SME amendment](https://www.sbp.org.pk/circulars/shsfd-circular-no-03-of-2026) · [G-4 circular](https://archive.sbp.org.pk/bprd/2025/CL21.htm) · [G-14 circular](https://www.sbp.org.pk/circulars/bprd-circular-letter-no-24-of-2025)

## Exact approval requested

For **P09 only**, approve one ordinary capture attempt of `sbp/fsafs-archive-2023/publisher-listing-1` from the exact [SBP archive workbook URL](https://www.sbp.org.pk/reports/annual/FSAFS/2023-Annual/DataTable/FSA_F_Archive_11_23.xlsx). Its purpose is private, noncommercial, SBP-attributed analysis of published numeric tables with provenance and structured-data validation. The proposal permits storing the original and local derivatives for up to 30 days after capture under a named retention owner. Retention ends earlier if the source or operator revokes permission. Follow the project's disposition process for originals, observations, caches and backups. Workbook processing is local, with macro execution, formula execution, external links, local embeddings, external models, publication and redistribution outside the approval.

An approving operator should identify the decision and retention owner. After a genuine response, bind the operator ID, decision reference, exact URL and version, companion disclaimer, purpose and expiry in the existing private `AcquisitionApproval`. An HTTP denial, unexpected format or unresolved scope ends this attempt. An alternative URL, dataset edition or processing scope requires its own review. P01–P08 and P10–P12 are outside this request.

## Evidence and downstream handoff

| Result | At this gate |
| --- | --- |
| Operator-approved versions and private artifact receipts | 0 |
| Verified real PDF spans, extraction pages, regulatory evidence runs and real indexed documents | 0 |
| Real financial observations and period/currency/unit comparisons | 0 |
| Real retrieval and answer-generation requests executed | 0 |

Task 402 has the separately validated Task 401 synthetic borrower statements and facilities. Real institution-level statements and real banking-sector indicators remain metadata leads with zero admitted fields or coordinates. Borrower and sector data retain separate purposes. Task 403 has issuer/version metadata and the three confirmed provision amendments. Original physical pages, extraction flags, whole-document transitions and other applicability facts await approved evidence.

The first quantitative evaluation is conditional on capture and uses author-reviewed reference values taken from original material. No independent human annotation was performed. PDF extraction, physical-page references, chunking, E5 and authorized PostgreSQL retrieval remain at the existing supported boundaries. [Task 401 financial baseline](banking-domain-data-validation.md) · [Task 401B validation](real-banking-data-validation.md) · [Acquisition runbook](../docs/runbooks/sbp-data-acquisition.md)

## Approval-gate validation

The Windows database-independent suite passed 358 cases, with 66 database cases deselected by the test selector. The synthetic financial evaluator reproduced all 96 expected outcomes, including 11 invalid records. Requirements, lint, formatting and type checks passed. The updated inventory has 81 candidates, 47 artifact links and eight relationships, with zero approved entries. Its SHA-256 is `b1f08d2a648b88bee853cd14805172ded8a47fe0a09f853a8c690c8c3d5c9f6c`, which binds metadata only.

The full PostgreSQL and Linux suites, dependency audits, image smoke, native/OCR benchmark and offline model checks are recorded in the Task 401B report. Those checks were not repeated for this metadata-only approval gate. Real checks await authorization and valid originals. The development database reports `0005_lexical_retrieval` and the persistent `bankintel_postgres_data` volume is present. The GitHub workflow query returned zero runs for exact baseline `139638d532fff1c2472f0c15a619942aa5f46324`.

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" -q
python -m scripts.evaluate_banking_data --out PRIVATE_TEMP_DIRECTORY
python -m scripts.sbp_corpus validate
python -m alembic current
docker volume inspect bankintel_postgres_data
gh api "repos/WaleedMatrix/BankIntel-AI/actions/runs?head_sha=139638d532fff1c2472f0c15a619942aa5f46324&per_page=20"
git diff --check
git status --short --branch
```

The working-tree changes are this proposal, three inventory notes and a permission evidence URL, and follow-up links in the corpus report, validation report and acquisition runbook. The previous Task 401B measurements remain in place. The branch is `banking-intelligence` at `139638d`, with changes uncommitted.
