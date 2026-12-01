# Task 403 regulatory obligation extraction evaluation

Task 403 adds a deterministic, evidence-backed regulatory candidate extractor. It retains exact provision coordinates and versioned provenance. Material ambiguity and unresolved qualifiers stay in review. Approved legal usage remains a separate decision. The task stops before compliance or regulatory comparison. [Capability and handoff](../docs/architecture/23-regulatory-obligation-engine.md) · [ADR 0023](../docs/adr/0023-regulatory-obligation-extraction.md)

## Publisher review on 2 December 2026

The target screen covered eight records from the existing 82-candidate inventory. Official listings establish publisher and subject matter. Source-use decisions for these regulatory records remain unreviewed. The previous attributed research notices and operator approvals cover separate exact financial publications and EasyData scope. The shortlisted regulatory records still lack a source-specific research-use basis and an exact approval for capture. The general disclaimer route was inaccessible in the publisher review. The InvestPak portal conditions describe a separate portal and purpose. [Main laws index](https://www.sbp.org.pk/laws-regulations) · [Prudential archive](https://archive.sbp.org.pk/publications/prudential/index.htm) · [Circulars index](https://www.sbp.org.pk/circulars) · [InvestPak conditions](https://investpak.sbp.org.pk/terms_and_conditions/pages)

| Inventory record | Disposition |
| --- | --- |
| Corporate/commercial prudential regulations, June 2024 | Pending exact-version research-use decision |
| SME financing prudential regulations, July 2026 | Pending exact-version research-use decision |
| AML/CFT/CPF regulations | Pending exact-version research-use decision |
| Corporate Governance Regulatory Framework | Pending exact-version research-use decision |
| Consumer financing prudential regulations, 2016 edition | Pending exact-version research-use decision |
| SME amendment circular 03 of 2026 | Pending exact-version research-use decision |
| Governance amendment circular letter 21 of 2025 | Pending exact-version research-use decision |
| Governance amendment circular letter 24 of 2025 | Pending exact-version research-use decision |

Zero regulatory artifacts were acquired or processed. No capture request was made while the permission gate remained unresolved. The two SBP financial PDFs were excluded. The existing inventory retains three supported provision-amendment relationships and five unresolved relationships. Real extraction and real regulatory evaluation denominators are zero. [Source inventory](sbp-source-inventory.json) · [Earlier acquisition decisions](sbp-401c-research-batch.md)

## Selection and annotation

Development recipes contain 40 fictional provisions. The fresh set contains 120 different synthetic provisions with changed actors, objects, numbers, dates, units and categories. Development and fresh instances share grammar families. The evaluation measures this controlled capability, with broader literal obligations counted in the full denominator when human review prevents release. The fixture author specified expected semantic associations and exact field literals independently of parser output. There was no independent human or legal-expert annotation.

The selected configuration is `literal-regulatory-v1`. It uses whole-clause deterministic recognition and exact replay of source and semantic verification. Local Qwen and hybrid extraction were left disabled. No obligation-model runtime, coverage or token comparison was measured. Existing offline model regressions are separate assertions about the established runtime.

| Result | Development | Fresh |
| --- | ---: | ---: |
| Original provisions | 40 | 120 |
| Exact obligations / released candidates | 32/32 | 96/96 |
| Full-corpus obligation recall | 32/38 | 96/114 |
| Predeclared supported obligation recall | 32/32 | 96/96 |
| Exact-match precision | 100% | 100% |
| F1 using full recall | 91.43% | 91.43% |
| Correct and present material citations | 198/198 | 594/594 |
| Material exceptions preserved for review | 2/2 | 6/6 |
| Required reviews detected | 8/8 | 24/24 |
| Unsupported releases on non-release provisions | 0/10 | 0/30 |
| Forged diagnostic candidates released by replay verification | 0/32 | 0/96 |

Fresh modality, actor, action, applicability, deadline and temporal association matched 96/96 each, including expected absent fields. The explicit time controls include six fixed dates, six event-relative deadlines, six review intervals and six retention periods. The scope controls include six explicit customer categories and six explicit product categories. Threshold value, direction, unit and scale each matched 24/24. Eighteen material obligations in the broad inventory stayed outside the release boundary due to qualification, unresolved reference or ambiguous modality. Six malicious clauses and six descriptive clauses supplied no qualifying obligation. Focused verifier tests also mutate subject, modality, action, product, direction, value, deadline, effective date, exception and run citation.

Fresh inventory SHA-256 is `49c4622f51dbcaf189ad8b8dc39e86f6c09d5a4695906f2205a66ca93fb5b0bc`. Development inventory SHA-256 is `0382f1e5a695748af8efefdf65a5677b6b0f96676247a8b01b51d8dbbc52700b`. The initial fresh run yielded result SHA-256 `32f65092a2ff796582344be702b3294cd17dc3d76066847fcb32d85c0e977dc5`. A subsequent audit added the resolved evidence scope to every result, including withheld provisions without field citations. Windows and network-disabled Linux then reproduced the same quality counts and identical result SHA-256 `14e2dcd844c023a32c053454fdecedae2d5509f02ae1e2aa0eb3ae0ac68b6a3f`. The grammar, scoring scripts and judgments kept the same fingerprints. This qualifies as controlled synthetic evidence acceptance for the declared grammar. Publisher permissions, real extraction and independent legal review remain open.

| Measurement for 120 provisions | Windows | Linux container, network disabled |
| --- | ---: | ---: |
| Total elapsed seconds | 3.80 | 2.62 |
| Provisions per second | 31.6 | 45.8 |
| Accumulated segmentation ms | 87 | 80 |
| Accumulated extraction ms | 958 | 614 |
| Accumulated positive replay verification ms | 960 | 676 |
| Peak traced Python allocation bytes | 4,609,339 | 4,606,238 |
| Model tokens and timeouts | 0 | 0 |

Extraction includes segmentation and citation assembly. Total runtime includes fixture preparation, independent scoring, negative replay and serialization. The timings are observations on one local development host.
A separate Windows replay recorded a peak process working set of 84,844,544 bytes.

The working tree was based on `bdde357a1f2681034b0457b1be005c4e345e8044` on `banking-intelligence`. The final frozen files had these SHA-256 fingerprints.

| File | SHA-256 |
| --- | --- |
| `regulatory_contracts.py` | `409a0725fb85416bad9d36938e66eac36f2435b325e0b2557d3f78e6a46e0feb` |
| `regulatory_extraction.py` | `db7a21742431597731d6a9ec0a033e6b330ef75ffbadc0b75acdac58604b93ad` |
| `regulatory_grammar.py` | `e04c07f37d93e74b221822463fdf0a5c9de0def32c4d7dab7284662577ed6917` |
| `regulatory_reference.py` | `6d0fd9d64a1830fc8b831866fc7c7f7fedf0df8434efdad8d439fef2365fb25f` |
| `evaluate_regulatory_extraction.py` | `47f5e7b90e3d5d1c9939814feb7a5a396b3681932ae604193d9279d636b012e5` |

## Reproduction

```text
python -m scripts.evaluate_regulatory_extraction --split dev
python -m scripts.evaluate_regulatory_extraction --split fresh
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
```

Linux service-backed tests add `--database-service`. Evaluation emits metadata and aggregate metrics only. Restricted regulatory content requires an approved local artifact and an explicit verified scope. [Acquisition runbook](../docs/runbooks/sbp-data-acquisition.md)

Regression command forms use verified local roots `models/task302`, `models/task305` and `models/task306` with model keys `e5`, `minilm-l6` and `qwen`. Output paths for evaluation and audits were private scratch paths. Linux model tests used a container with pinned test dependencies, a read-only checkout mount and `--network none`.

```text
python -m scripts.sbp_corpus validate
python -m scripts.evaluate_banking_data --out <scratch>
python -m scripts.evaluate_financial_calculations --measure --output <scratch>/ratios.json
python scripts/evaluate_native_pdfs.py --repeats 1 --output <scratch>/native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output <scratch>/chunks.json
python -m pytest tests/embedding_runtime.py -q
python -m pytest tests/reranker_runtime.py -q
python -m pytest tests/generation_runtime.py -q
python -m scripts.audit_dependencies constraints-linux-py311.txt
python -m scripts.audit_dependencies constraints-windows-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
python -m alembic history
docker build --progress plain --tag bankintel-ai:task403-standard .
python scripts/validate_container.py --image bankintel-ai:task403-standard --skip-build
git diff --check
git check-ignore .env artifacts/task403.json models/task302/example.onnx
```

## Regression and release evidence

| Final engineering check | Windows, Python 3.11.9 | Linux, Python 3.11.18 |
| --- | ---: | ---: |
| Unit suite | 426 passed | 426 passed |
| Unit coverage | 90.67% | 90.52% |
| Disposable PostgreSQL integration cases in the full suite | 68 | 68 |
| Full suite | 494 passed | 494 passed |
| Full coverage | 92.75% | 92.64% |
| Required skips | 0 | 0 |

The first Windows full run failed the required database gate while Docker Desktop was offline. The final Windows and Linux runs both passed the pip consistency, Ruff lint and format, mypy and required coverage gates. The disposable PostgreSQL runs exercised ingestion, persistence and existing migration behavior. The separate development database container was stopped during validation and its volume was preserved.

- The banking fixture evaluation and 82-candidate inventory validation passed. The financial calculation regression reproduced SHA-256 `35d4e226be7473fac3b1ded1a1f70a5d80db43a82ffa830c066f0099e12783`. Native PDF extraction, English OCR and chunking benchmarks returned exit code 0. Windows OCR routed all 14 expected page decisions correctly, with exact text on 11 of 12 readable OCR pages and 3 of 3 financial strings preserved. The standard Linux container also passed the required OCR command with networking disabled.
- Genuine E5, MiniLM and Qwen gates passed 3, 3 and 1 cases respectively on Windows and on network-disabled Linux. The first Linux E5 invocation used the upstream display name and failed registry selection. The retry used the registered key `e5` and passed all three tests. Task 403's Linux extractor reproduced the Windows result digest in a container with `--network none`.
- The standard Dockerfile build and candidate image smoke test passed, with healthy PostgreSQL, successful migrations, HTTP 200 liveness and readiness, HTTP 404 for production OpenAPI and docs, and graceful shutdown. The persistent `bankintel_postgres_data` volume remained in place. The isolated integration and smoke paths use disposable PostgreSQL and Task 403 adds no migration beyond the existing `0006_reviewed_pdf_ranges` head.
- Runtime, development and optional embedding audits reported zero known vulnerabilities. A separate OSV query returned zero matches across 76 Linux, 78 Windows and 16 optional embedding pins.
- GitHub Actions returned zero runs for preflight revision `bdde357a1f2681034b0457b1be005c4e345e8044`. The working-tree candidate has no hosted run. Hosted validation remains unverified.
- No obligation model was provisioned or invoked. Optional LLM and hybrid quality and latency measurements are unexecuted. The deterministic approach covered the declared synthetic grammar, and unresolved qualifications remain explicitly routed to review.

## Changed files

- New domain files are `regulatory_contracts.py`, `regulatory_extraction.py` and `regulatory_grammar.py` under `src/bankintel/banking/`. Existing `requirements.py`, `identity.py` and `quantities.py` reuse the banking authority, identity and quantity contracts.
- New evaluation files are `scripts/evaluate_regulatory_extraction.py` and `scripts/regulatory_reference.py`. Test changes are `tests/unit/test_regulatory_extraction.py` and `tests/integration/test_banking_document_evidence.py`.
- The ADR, architecture and evaluation report are new. Updates to `README.md`, `docs/roadmap.md`, `docs/technical-debt.md`, `docs/runbooks/local-development.md` and `docs/runbooks/sbp-data-acquisition.md` describe the boundary and pending rights approval.

## Task 404 interface

The scoped `ObligationExtraction` carries stable candidate and source identities, exact version and extraction history, cited material fields, qualifiers, optional effective dates and explicit review disposition. Compare typed thresholds and schedules only where the quantities, roles, units, periods and scope align. Ambiguous applicability, legal effect of cross-references, material exceptions and missing-intent claims require review. [Comparison handoff](../docs/architecture/23-regulatory-obligation-engine.md)
