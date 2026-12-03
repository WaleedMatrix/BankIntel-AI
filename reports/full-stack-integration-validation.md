# Task 602 full-stack validation

The live build uses the same six screens as the recorded workstation. It reads a PostgreSQL-backed synthetic source, calculates the eight governed ratios, displays written-policy findings and submits scoped requests to the real MCP and LangGraph services. The recorded build uses its packaged data.

## Hosted PostgreSQL investigation

GitHub Actions run 46967358539 completed six jobs successfully. The PostgreSQL job ran 561 tests and recorded two failures. Both `test_research_and_integrated` and `test_fixed_stdio_launcher` stopped when the stdio client handed the capture stream to the subprocess launcher. Linux attempted to call `stderr.fileno()` and raised `io.UnsupportedOperation`. The database, packages and OCR provisioning steps had succeeded. The launcher now supplies a real OS-backed diagnostic stream without changing the test capture setting, the required PostgreSQL checks or the coverage gate. The two affected checks passed locally with `--capture=tee-sys`. The candidate has no hosted run. [Historical PostgreSQL job](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46967358539/job/143771970878)

A pinned Node setup and focused recorded frontend job were added to the existing workflow. It runs clean dependency installation, lint, type checking, production build and Playwright in Chromium. The Next.js lint preset still resolves React, JSX accessibility and import plugins whose peer ranges stop at ESLint 9. The tested ESLint 10 install produced invalid peers, so the compatible Task 601 pin stays in place.

## Commands

```powershell
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit -q
$env:BANKINTEL_TESSERACT = 'C:/Program Files/Tesseract-OCR/tesseract.exe'
$env:BANKINTEL_TESSDATA = 'C:/Program Files/Tesseract-OCR/tessdata'
python -m pytest --database --require-database -rs --cov=bankintel --cov-fail-under=90 --capture=tee-sys -q
python -m pytest tests/unit/test_workflows.py::test_fixed_stdio_launcher tests/integration/test_agent_postgres.py --database --require-database --no-cov --capture=tee-sys -q
python -m scripts.validate_live_frontend --model-root models/task306 --screenshots reports/full-stack-screenshots --browser msedge
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output "$env:TEMP/bankintel-602-e5.json"
python scripts/audit_dependencies.py constraints-linux-py311.txt --output "$env:TEMP/bankintel-602-runtime-audit.json"
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev --output "$env:TEMP/bankintel-602-dev-audit.json"
python scripts/validate_container.py
git diff --check
```

```powershell
cd apps/web
npm ci --prefer-offline
npm run lint
npm run typecheck
npm run build
npm audit --audit-level=high
$env:BANKINTEL_BROWSER = 'msedge'
$env:BANKINTEL_SCREENSHOTS = $env:TEMP + '/bankintel-602-recorded'
npm test
```

## Results

| Check | Observed result |
| --- | --- |
| Required backend suite | 562 passed with zero skips and 92.10% branch coverage. The PostgreSQL job retained its 90% gate. |
| Backend unit selection | 491 passed and 71 PostgreSQL tests were deselected by the explicit unit marker. The PostgreSQL tests ran in the required suite. |
| Python validation | pip check, Ruff and mypy passed. |
| Python dependency audits | The pinned runtime and development audits reported zero known vulnerabilities. |
| Offline E5 regression | 22 held questions, including 20 answerable questions. Recall@5 reached 20/20 and MRR@10 reached 0.9167. The live MCP path uses lexical candidates. |
| Frontend engineering | Clean lockfile installation, lint, TypeScript and both production builds passed. npm audit reported zero vulnerabilities. |
| Recorded browser | 13 passed in Edge. The six pages passed the seven-width and both-theme checks. The recorded host returned 404 for the live API. |
| Live browser | Passed using the actual loopback FastAPI process, migrated disposable PostgreSQL, local Qwen, MCP and LangGraph. |
| Linux container smoke | Passed with the current source layered onto the previously verified Task 502 runtime image. |
| Fresh standard container build | Two attempts stopped at dependency resolution before container startup. |

The live journey verified the cited Cedar reserve value of 2.50%, inspected attributed ratio operands and deterministic written-policy findings, and followed all nine integrated MCP calls to the human checkpoint. An analyst could inspect the draft. The authorized reviewer approved that run and rejected a separate draft with a reason. The controls also denied an analyst's review request, a stale or duplicate decision, an ungranted source, and a cross-origin write. An invalid model root caused an actual MCP launch failure. A missing model returned an explicit unavailable state. A process restart returned an unavailable checkpoint.

The Windows 11 Pro test host used an Intel Core i7-8550U with four cores, eight logical processors and 15.81 GiB visible RAM. The final browser journey took 73.86 seconds including API startup and test setup. The grounded workflow completed in 19.90 seconds and the integrated workflow reached review in 18.35 seconds. The two grounded-answer MCP calls took 7.53 and 6.44 seconds, including retrieval and verification. The API process reached a sampled 183,644,160-byte working set. This measurement covers the API process alone. The selected Qwen files occupied 1,117,336,935 bytes and the local runtime files occupied 48,893,387 bytes. The workload is a small local demonstration. [Task 306 child-process inference measurements](grounded-generation-evaluation.md) · [Pinned generation registry](../configs/generation-models.json)

### Actual browser captures

| Live interaction | Screenshot |
| --- | --- |
| Grounded Qwen answer and physical citation | [Live Copilot](full-stack-screenshots/01-live-copilot.png) |
| Current ratio and exact inputs | [Live financial analysis](full-stack-screenshots/02-live-financial.png) |
| Written-policy findings and report | [Live compliance](full-stack-screenshots/03-live-compliance.png) |
| Specialist and MCP trace progress | [Actual run](full-stack-screenshots/04-live-execution.png) |
| Reviewer and exact draft fingerprint | [Human checkpoint](full-stack-screenshots/05-live-checkpoint.png) |
| Backend-confirmed approval | [Reviewed draft](full-stack-screenshots/06-live-reviewed.png) |

The live screenshots were visually checked for readable evidence, explicit run and review status, and access to the draft actions. Browser tests exercised keyboard submission and dismissal. A manual screen-reader check was unavailable in this session.

### Container build and fallback

The first build could not resolve the pinned `cryptography==50.0.2`. The retry could not resolve `pydantic-core==2.50.5`, the same version required by the pinned Pydantic. A direct index query from the pinned base image did list the cryptography release. The exact cause of the BuildKit resolver failures remains open. [Cryptography release and artifacts](https://pypi.org/project/cryptography/50.0.2/#files)

The fallback exercised the current application source inside the previously verified Linux runtime with disposable PostgreSQL. It passed the migration to `0006_reviewed_pdf_ranges`, non-root OCR worker startup and shutdown, HTTP liveness and readiness, production documentation restrictions and graceful API shutdown. This exercises runtime and database behavior with the existing dependency layer. A fresh standard image build remains a release check.

```powershell
@'
FROM bankintel-ai:task502-verified
COPY src/bankintel/ /opt/venv/lib/python3.11/site-packages/bankintel/
'@ | docker build --network none -f - -t bankintel-ai:task602-smoke .
python scripts/validate_container.py --image bankintel-ai:task602-smoke --skip-build
```

## Scope and release boundary

Only the approved synthetic profile participates in live inference. A distinct synthetic version in PostgreSQL exercises denial of ungranted evidence. The tests check session authentication, origin checks, server-authorized reviewer capabilities, and exact challenge replay. The workstation reflects model or tool failures without substituting recorded results. A restarted API invalidates process-local sessions and checkpoints.

Task 701 can distribute the recorded frontend independently. Controlled live use requires an operator-managed PostgreSQL 17 and pgvector instance, Python 3.11, Node.js, a verified local Qwen bundle for grounded answers, and a single API process. Interactive Web deployment, real financial and regulatory evidence, and durable reviewer identity remain subject to their separate acceptance and source-use boundaries. [Architecture](../docs/architecture/28-full-stack-integration.md) · [Exact local launch](../docs/runbooks/local-full-stack-development.md)

The development volume `bankintel_postgres_data` remained present. The changes are uncommitted on `enterprise-frotend`, based on `d0c9f9b`.
