# Task 501 MCP integration validation

Task 501 adds an official MCP SDK 2.3.0 stdio executable, strict schemas, server-owned evidence selection, and metadata-only execution traces. The implementation uses the existing document, retrieval, grounded generation, financial, compliance and reporting services. Report drafts always require human review. [Architecture and tool list](../docs/architecture/25-mcp-server.md) · [Launch and client setup](../docs/runbooks/mcp-local-development.md)

## Protocol workflow

The focused tests launch the application with the official stdio client and negotiate initialization. They inspect the schemas of all eight tools, call the banking services, and verify structured outputs and execution IDs. A disposable PostgreSQL integration test registers versioned synthetic evidence, publishes a default lexical generation, searches for the Cedar reserve floor, opens the exact matching physical page, and runs the eight ratios and synthetic risk rules for a separately selected fictional statement. The final tool returns an immutable draft with the same calculation records and review state.

An Internal control document is indexed but outside the operator's exact resource grant. It stays outside the search response. The protocol rejects direct access to that version, a mismatched run for the approved version, and a page beyond the extraction range. The client also exercises malformed dates, an unissued financial selector, an oversized request, and an attempted scope argument. Safe error responses and completion traces omit submitted inputs. A separate SDK test verifies the timeout and full-result size limits.

The first Windows disposable-database probe exposed the platform's default asyncio loop incompatibility with async psycopg. The stdio executable now uses the same selector loop as the existing ingestion worker.

The Windows retry passed the end-to-end workflow. With the existing pinned Qwen bundle enabled, the same client also received one verified claim for the fictional 2.50% reserve floor. Its citation matched the approved document version. Without a provisioned generator the client receives the typed `model_unavailable` failure.

The SDK's auto-negotiating stdio client also discovered eight tools and received the structured empty-scope search disposition. A separate startup probe closed stdin immediately and observed exit code 0 with clean stdout and stderr.

## Commands

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest tests/unit/test_mcp_tools.py -q --no-cov
python -m pytest tests/integration/test_mcp_postgres.py --database --require-database -q --no-cov
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m scripts.sbp_corpus validate
python -m scripts.evaluate_banking_data --out <scratch>
python -m scripts.evaluate_financial_calculations --measure --output <scratch>/ratios.json
python -m scripts.evaluate_regulatory_extraction --split fresh --output <scratch>/regulatory.json
python scripts/evaluate_native_pdfs.py --repeats 1 --output <scratch>/native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output <scratch>/chunks.json
python scripts/validate_container.py --image bankintel-ai:task501-verified
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
python -m alembic history
git diff --check
```

Linux's disposable service-backed run adds `--database-service`. The integration suite can exercise the provisioned Qwen runtime when `TEST_MCP_LOCAL_GENERATION_ROOT` points at the existing verified artifact root.

## Final validation

| Check | Windows, Python 3.11.9 | Linux, Python 3.11.18 |
| --- | ---: | ---: |
| Unit tests passed | 483 | 483 |
| Unit coverage | 90.27% | 90.13% |
| Disposable PostgreSQL integration cases | 69 | 69 |
| Full suite passed | 552 | 552 |
| Full application coverage | 92.57% | 92.45% |
| Required skips | 0 | 0 |

Both platforms passed pip consistency, Ruff lint and format, mypy, the banking corpus regression and existing migration history. The three focused MCP tests include the two official-client tests and the disposable PostgreSQL stdio workflow. Application coverage includes the real MCP subprocess.

- The financial ratio and regulatory extraction evaluators reproduced their existing result fingerprints. The native PDF, English OCR and chunking regressions passed.
- The standard application container built and passed its smoke checks with disposable PostgreSQL, non-root ingestion, readiness and clean shutdown.
- The pinned runtime, development and optional embedding audits reported zero known vulnerabilities. The development audit includes the MCP SDK.
- The persistent development volume `bankintel_postgres_data` retained its creation identity. Task 501 adds neither tables nor migrations.

## Scope and handoff

The launch profile and database credentials belong to the operator. The client can only invoke read-only operations inside the selected synthetic inventory. Real SBP regulatory and financial observations remain outside controlled use. Task 502 can consume discovered schemas and execution references while forwarding review-required results to the human checkpoint described by the roadmap.

The connected GitHub lookup verified that CI run 9 passed for baseline commit `c3cda9db890fb14b3487cdf73fb5d5005e361ad7`. The local Task 501 changes are uncommitted, so validation for this candidate is local. [Baseline CI run](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46747030472)

## Changed files

- `src/bankintel/mcp_tools/` contains the launch entry point, operator and wire contracts, service adapters and official SDK dispatch.
- `tests/unit/test_mcp_tools.py` and `tests/integration/test_mcp_postgres.py` contain focused protocol and disposable database controls.
- `pyproject.toml` and the Windows and Linux constraint files pin the optional SDK and its dependencies. The main HTTP runtime keeps its existing dependency set.
- The README, roadmap, ADR 0024, this report, the architecture and the runbook document the local authority boundary and workflow.
