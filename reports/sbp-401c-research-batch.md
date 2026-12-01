# Task 401C SBP research acquisition batch

Task 401C-R used the two existing originals and reconciled all 252 physical pages. The stock-limit outcomes below remain the historical 401C baseline. [Reviewed large-document results](large-financial-document-extraction.md)

**Two official SBP PDFs acquired and byte-verified. Zero eligible extractions.** The operator authorized bounded private research acquisition on 30 November 2026 under `bankintel-project-owner`, also the retention owner. This superseded the proposed P09-only scope. The batch reviewed all 81 original candidates and one newly identified publisher chapter. The existing evidence policy withheld both PDFs after resource-limit failures. [Per-candidate decisions and receipts](sbp-401c-batch-inventory.json) · [Financial input inventory](sbp-401c-financial-inputs.md)

## Source permission and availability

| Disposition | Count | Decision |
| --- | ---: | --- |
| Documented basis for attributed research | 7 | Five FSAFS artifacts and two EasyData series |
| Individually approved and attempted | 4 | Exact SBP editions, HTTPS URLs and publication-specific terms |
| Acquired | 2 | 2,857,717 original bytes |
| Attempt rejected on media type | 2 | FSAFS 2011–2023 archive XLSX and 2017–2021 PDF. The existing format gate rejected both responses. |
| Stopped on HTTP 403 during screening | 1 | FSAFS 2018–2022 |
| Exact official CSV route unresolved | 2 | EasyData policy target rate and average PKR per U.S. dollar |
| Pending source-use terms | 75 | Eight of these also have publisher-reported lengths above 20 MiB |

The four acquisition approvals cover private, noncommercial, SBP-attributed research. The FSAFS research-purpose notices apply to their respective financial publications. The 2019–2023 full report also contains its own research-purpose statement, checked privately against the acquired original. The Banks chapter has separate exact-version local E5 approval within this batch. The recorded maximum retention is 365 days, with review at 90-day intervals and earlier disposition on revocation. Original bytes and derivative evidence stay in private storage. [FSAFS archive](https://archive.sbp.org.pk/reports/annual/FSAFS/2023/2023.htm) · [2019–2023 publisher listing](https://www.sbp.org.pk/our-operations/publications/financial-statement-analysis-of-financial-sector/415/financial-statement-analysis-of-financial-sector-2019-2023) · [2023 research-purpose notice](https://www.sbp.org.pk/reports/annual/FSAFS/2023-Annual/Disclaimer.pdf)

EasyData's indexed Help establishes attributed research use and describes the public CSV path. The public portal returned HTTP 403 from the current environment, and neither series has a verified exact export URL. The official portal describes sign-in for its API. No alternate session route, login or unsupported endpoint was used. The remaining SBP prudential, quarterly, stability, AML, governance and circular candidates retain their own pending source-use decisions. Official bank investor listings, UBL's site terms, and the reviewed bank disclaimers are evidence of publication or site rules. They did not establish the needed research scope for the selected reports. FMU guidance remains separately pending. [EasyData Help](https://easydata.sbp.org.pk/apex/f?p=10%3A10%3A16769607972284%3A%3ANO%3A%3A%3A) · [EasyData public entry](https://easydata.sbp.org.pk/apex/f?p=10%3A1%3A0%3A) · [SBP disclaimer](https://www.sbp.org.pk/our-operations/disclaimer) · [UBL terms](https://ubldigital.com/Terms-of-Use) · [FMU guidelines](https://www.fmu.gov.pk/fmu-regulations-guidelines/)

## Captured artifacts

| Inventory version | Physical pages | Bytes | SHA-256 |
| --- | ---: | ---: | --- |
| `sbp/fsafs-2023/publisher-listing-1` | 213 | 2,056,187 | `914c5bb1b5de98df8f4675c790ada2d424d5156cf588a01010758f3940770860` |
| `sbp/fsafs-2023-banks/publisher-listing-1` | 39 | 801,530 | `33c24f75e1434fc5ada67483ba6a8464f62dde70857501cea95e008c76db56b5` |

The two captures took place on 30 November 2026. Their private approval files pin their measured digests for replay. Original and final URLs, precise UTC timestamps, editions, reporting periods, and decision references are in the metadata-only batch inventory. The originals are stored under the existing ignored local artifact root. The publisher's reporting period is 2019–2023. Calendar publication dates remain unknown in the inventory.

## Real ingestion and evaluation

| Outcome | First disposable run | Stock-limit retry |
| --- | --- | --- |
| Accepted manifests and byte-verified originals | 2/2 | 2/2 |
| Full FSAFS report | Failed at page limit (213 pages, cap 100) | Failed at page limit |
| Banks chapter | Failed at 15-second native extraction limit | Failed at object limit |
| Complete, partial, failed | 0 complete, 0 partial, 2 failed | 0 complete, 0 partial, 2 failed |
| Eligible structured tables | 0 | 0 |
| E5 generations and real retrieval requests | 0 generations, 0 requests | 0 generations, 0 requests |

Both evaluations used the existing admission, durable queue, extraction history, artifact verification and evidence eligibility logic with disposable PostgreSQL. They preserved all four terminal outcomes with stock resource limits and no automatic review override. The extraction subprocess emitted no assessed pages or evidence blocks in either run. No OCR evidence was produced. Query definitions for 17 requests and 30 independently selected original PDFium numeric literals were retained privately. The extractor returned 0/30 same-page numeric literals because it emitted no evidence. This measures bounded extraction coverage on the probes. Financial cell accuracy, retrieval performance and answer quality remain unmeasured.

A separate read-only count reproduced the Banks chapter's cumulative object gate. It reached 100,861 objects at physical page 20 against the 100,000 limit, with 5,470 objects on that page. The count reached the limit in 11.19 seconds on the retry host.

No XLSX or CSV entered the structured ingest pipeline. No regulatory PDF was captured. No real field is calculation-ready. Task 403 retains the three confirmed provision-level amendment relationships and five unresolved links from the existing metadata. Regulatory source coordinates and applicability still require admitted evidence. [Financial handoff](sbp-401c-financial-inputs.md) · [Original proposal and permission review](sbp-real-world-pilot.md)

Both stored receipts matched the reviewed SBP publication identities and source URLs, and offline replay reverified both hashes. Source attribution at the receipt boundary was 2/2. The captured reporting span is 2019–2023. Normalized observations, structured datasets and financial citation units are all zero, so no observation-level attribution score is available.

## Reproduction

```text
python -m scripts.sbp_corpus validate
python -m scripts.sbp_corpus capture --approval PRIVATE_APPROVAL.json --root PRIVATE_STORE
python -m scripts.sbp_corpus replay --approval PRIVATE_APPROVAL.json --root PRIVATE_STORE
python -m scripts.sbp_corpus pdf-case --approval PRIVATE_APPROVAL.json --root PRIVATE_STORE --physical-pages REVIEWED_COUNT --expected-job REVIEWED_EXPECTATION --lifecycle active
python -m alembic upgrade head
python PRIVATE_PILOT_RUNNER.py
```

The pilot runner and its inputs are retained in the ignored local pilot directory. It calls the existing public-document evaluator, preserves failed runs as metrics and checks evidence eligibility before attempting the E5 path. Use a fresh disposable PostgreSQL instance marked `bankintel.disposable=on`. The runbook covers the official EasyData workflow and SHA-256-bound import of operator-provided originals. [Acquisition runbook](../docs/runbooks/sbp-data-acquisition.md)

## Engineering validation

| Check | Windows | Linux |
| --- | --- | --- |
| Unit coverage gate | 362 passed, 90.59% | 362 passed, 90.66% |
| Full gate with required PostgreSQL | 428 passed, 92.96% | 428 passed, 93.02% |
| PostgreSQL cases | 66 passed | 66 passed |
| Full-suite skips | 0 | 0 |
| Real acquisition and disposable ingestion | Two originals, two runs per original | Covered by automated tests. The live pilot ran on Windows. |

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m scripts.sbp_corpus validate
python -m scripts.evaluate_banking_data --out PRIVATE_REPORT_ROOT
python -m alembic history
python -m alembic current
git diff --check
```

Local package, lint, format, type, test, inventory and synthetic evaluation checks passed. The OSV PyPI batch checked 78 Windows, 76 Linux and 16 embedding pins and returned zero matches. The read-only development check returned `0005_lexical_retrieval (head)`. The development container was healthy, and the existing `bankintel_postgres_data` volume retained its creation timestamp of 25 November 2026. All pilot and integration write activity used disposable infrastructure. The targeted hosted GitHub Actions lookup returned zero runs for `139638d532fff1c2472f0c15a619942aa5f46324`. Hosted validation remains pending. Git changes remain local on `banking-intelligence`.

The Windows package wheel built successfully using the constraints file. The offline smoke image layered the updated acquisition module over the previously validated pinned runtime image. `docker build --network none` and the network-disabled import check passed, followed by `python -u scripts/validate_container.py --image bankintel-ai:task401c-app --skip-build`. The non-root runtime started the OCR worker, reached Alembic head in disposable PostgreSQL, returned HTTP 200 on liveness and readiness, returned HTTP 404 on production docs and shut down gracefully. A fresh build of the full repository Dockerfile remains unexecuted. The live real-document E5 index and retrieval evaluation remained blocked at evidence eligibility.
