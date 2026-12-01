# Phase 4 banking intelligence validation

Task 404 composes the Phase 4 domain, financial calculation, and evidence-backed obligation contracts into internal analytical services. The decision boundary is controlled analyst use with fictional data, exact governed references, and human review. Real SBP regulatory evidence remains unavailable. Real financial observations remain ineligible. Earlier acquisition decisions and evaluation reports remain part of the [Phase 4 evidence trail](../docs/roadmap.md).

## Reference design

The integrated reference set includes the 24 existing fictional compliance scenarios and current and prior close selections for all 30 fictional customers. The compliance reference maps authored scenario tags to expected typed findings before any comparisons. The financial oracle reuses the separately implemented Task 402 rational arithmetic reference. Independent synthetic cutoff and direction values determine expected dispositions from the reference values. Eight current-period ratios and a net margin deterioration disposition are checked for each customer. The oracle checks the current-period exact value and display rounding wherever a result is calculated.

Focused controls exercise discrete and decimal thresholds, reversed operators, currency and unit mismatches, policy coverage, conflicting editions, date and deadline boundaries, literal approval recipients, withheld material qualifications, unavailable and incompatible financial inputs, report replay, and unauthorized selectors. A versioned synthetic Task 403 document case verifies that a reviewed extraction may be compared only for a schedule with the same trigger and time unit. Changing the reviewed extraction invalidates that review grant.

These are reproducible synthetic references authored within the repository. External legal, operational and credit-outcome validity are outside this evaluation.

## Integrated results

All 55 focused tests passed. The core corpus contains 54 distinct scenarios. The compliance run matched 24 of 24 expected outcomes. The 30 financial selections matched all 240 current-period calculation statuses, including exact values and display rounding for all 148 calculated ratios. The risk assessment matched 240 of 240 current-period rule dispositions and 30 of 30 trend dispositions.

| Written policy outcome | Cases |
| --- | ---: |
| Aligned | 3 |
| More restrictive | 3 |
| Potential gap | 4 |
| Missing policy evidence | 4 |
| Conflicting evidence | 2 |
| Review required | 8 |

The focused controls separately confirmed the `not_applicable` outcome for an explicit target outside the regulatory category. Two expired policy editions with incompatible written modalities returned missing evidence on the selected date. Unauthorized or unknown explicit selectors failed closed. The public-only report had the same content as a report produced with the unauthorized policy removed.

| Financial disposition | Current-period indicators | Net margin trends |
| --- | ---: | ---: |
| Triggered | 6 | 10 |
| Within the configured boundary | 142 | 9 |
| Unavailable | 54 | 11 |
| Incompatible | 38 | 0 |
| Total | 240 | 30 |

Of the 240 current-period ratio results, 148 were calculated, 50 unavailable, 38 incompatible, and 4 nonmeaningful. An exact boundary test verifies strict and inclusive cutoff behavior before display rounding. A focused test with two identical period selections yields an incompatible trend.

## Synthetic report examples

- A matching fictional policy for the same explicit target yields `aligned`. The report is Internal and retains the source roles and both record identities. The deterministic summary is “Written policy assessment: aligned. Human review required.”
- A narrower cut-off in the same unit and operator direction can yield `more_restrictive`. A mismatch between “obtain approval from the board” and “obtain approval from the supervisor” yields `review_required` because authority precedence is unestablished.
- The Internal report for fictional `customer-02` retains nine exact calculation records and 25 evidence references. Its deterministic summary is “Synthetic financial indicators: 6 triggered and 0 unresolved of 9. Human review required.”

## Reproduction

```text
python -m pytest tests/unit/test_banking_intelligence.py -q --no-cov
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m scripts.sbp_corpus validate
python -m scripts.evaluate_banking_data --out <scratch>
python -m scripts.evaluate_financial_calculations --measure --output <scratch>/ratios.json
python -m scripts.evaluate_regulatory_extraction --split fresh --output <scratch>/regulatory.json
python scripts/evaluate_native_pdfs.py --repeats 1 --output <scratch>/native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output <scratch>/chunks.json
python scripts/validate_container.py --image bankintel-ai:task404-final
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
python -m alembic history
git diff --check
```

Linux service-backed testing adds `--database-service` and uses disposable PostgreSQL. The report functions are deterministic and invoke no model. Existing model assets are unnecessary for this task's reference run.

## Regressions and release evidence

| Final check | Windows, Python 3.11.9 | Linux, Python 3.11.18 |
| --- | ---: | ---: |
| Unit tests passed | 481 | 481 |
| Unit coverage | 90.66% | 90.52% |
| PostgreSQL integration cases in the full suite | 68 | 68 |
| Full-suite tests passed | 549 | 549 |
| Full-suite coverage | 92.64% | 92.54% |
| Required skips | 0 | 0 |

Both platforms passed pip consistency, Ruff lint and format, mypy, migration history, the inventory validation, and the banking corpus regression. The final standard container built and passed smoke validation against disposable PostgreSQL. The smoke test verified non-root worker startup, liveness and readiness, disabled production API docs and graceful shutdown.

- The Task 402 ratio benchmark reproduced the frozen 660-outcome result with SHA-256 `35d4e226be7473fac3b1ded1a1a1f70a5d80db43a82ffa830c066f0099e12783`.
- Task 403 reproduced 96 of 96 supported obligations, 594 of 594 correct citations and the frozen result SHA-256 `14e2dcd844c023a32c053454fdecedae2d5509f02ae1e2aa0eb3ae0ac68b6a3f`.
- Native PDF, English OCR and chunking regression commands passed. Runtime, development and optional embedding dependency audits reported zero known vulnerabilities.
- Dedicated model experiments were carried forward from Task 403. Task 404 adds no inference path and did not repeat those experiments.
- The hosted workflow lookup for base commit `da543dde5a010b05e9d7092539a598901dfebe1e` returned HTTP 404 through the unauthenticated GitHub API. The connected GitHub lookup also failed before returning results. No successful hosted run was verified for the working-tree candidate.
- The persistent development volume `bankintel_postgres_data` kept its existing creation identity. The migration chain retains head `0006_reviewed_pdf_ranges`. Credentials, model weights, and temporary evaluation artifacts were checked against Git exclusions.

## Implementation and handoff

- New modules under `src/bankintel/banking/` are `compliance.py`, `financial_risk.py`, and `reporting.py`. `evidence.py` provides a shared opaque diagnostic for unavailable or unauthorized selections.
- The integrated controls are in `tests/unit/test_banking_intelligence.py`. The README and roadmap document the accelerated seven-phase portfolio plan.
- Task 501 can adapt the five typed services using server-built scopes. The architecture describes the accepted selectors, rule versions, evidence restrictions and review behavior. [Banking intelligence services](../docs/architecture/24-banking-intelligence-services.md)

## Phase 4 acceptance recommendation

Accept Phase 4 for controlled local analysis of the governed synthetic corpus. The reference checks support written-policy comparisons and selected financial indicators under the documented capability boundary. Reports require human review. Production use remains gated on real evidence eligibility, hosted validation and the applicable governance decisions.

The working tree on `banking-intelligence` contains nine Task 404 paths, all unstaged. Changes stop at the internal service boundary documented for Task 501.
