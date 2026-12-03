# BankIntel AI v1.0.0 release validation

**Recommendation:** Prepare the portfolio release for owner review. Public promotion depends on the final integrated Git SHA passing hosted CI and verification of an authorized Vercel deployment. The verified operating boundary is a static, recorded public artifact and a separate private live workstation.

## Release evidence

| Check | Result |
| --- | --- |
| Version metadata | Python distribution and Next.js package prepared as 1.0.0 |
| Python lint, format and typing | pip check, Ruff and mypy passed |
| Windows CI-style unit run | 491 passed; 71 PostgreSQL tests deselected by the unit marker. |
| Windows required PostgreSQL suite | 562 passed, including all 71 database cases, with zero skips and 92.08% application coverage. |
| Recorded browser suite | 13 Playwright cases passed on the local static build, including the desktop and mobile matrix, theme, routes, and unavailable live API tests. |
| Private live browser suite | One complete Playwright journey passed against the disposable PostgreSQL profile with genuine local Qwen inference, MCP activity, and separate human approval and rejection. |
| Local model checks | The pinned Qwen GGUF and llama.cpp runtime passed integrity checks. The existing E5 held split replay completed. E5 and both MiniLM offline runtime gates passed, three cases each. |
| Frontend installation and audit | Clean npm install, lint, type check and production build passed. npm audit reported zero known vulnerabilities. |
| Pinned dependency audits | Python runtime, Windows development and optional CPU model dependency audits reported zero known vulnerabilities. |
| Original MCP failure regression | Two affected tests passed locally with `--capture=tee-sys` and required disposable PostgreSQL. |
| Fresh standard Dockerfile | Built successfully without changing the Python pins. The Linux image reached migration head `0006_reviewed_pdf_ranges`. Readiness, liveness, production docs restrictions, non-root OCR worker and graceful shutdown passed. The required OCR evaluation passed in the image with networking disabled (13 positive routes and one negative, zero routing errors). |
| Hosted CI | No workflow run was found for the Task 602 branch tip `60ec960`. The uncommitted Task 701 candidate has no hosted run. |
| Vercel deployment | Pending owner authorization. No production URL was observed. |

The historical hosted PostgreSQL job failed in MCP subprocess creation, where the pytest capture stream lacked a file descriptor. The launcher uses an OS-backed diagnostic stream. The previous two fresh Docker build failures were dependency-resolution failures. Task 701 reran the existing standard build against the same pins. The passing result uses a new standard image and the existing smoke procedure. The cached-runtime smoke from Task 602 remains separate evidence. [Historical PostgreSQL job](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46967358539/job/143771970878) · [Task 602 validation](full-stack-integration-validation.md)

## Validation commands

Run Python checks from the repository root in the pinned Python 3.11 environment. Database commands require an isolated PostgreSQL profile with pgvector and the configured offline OCR engine.

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit
python -m pytest --database --require-database -rs --cov=bankintel --cov-fail-under=90
python scripts/validate_container.py --image bankintel-ai:task701-standard
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output <scratch-file>
python -m scripts.validate_live_frontend --model-root models/task306 --screenshots <scratch-folder> --browser msedge
```

Frontend commands from `apps/web` were `npm ci`, `npm run lint`, `npm run typecheck`, `npm run build`, `npm test` and `npm audit`. The public browser and build commands use `BANKINTEL_PUBLIC_DEMO=1`. See the configured package pins and model job in the [required workflow](../.github/workflows/ci.yml) and the [public deployment runbook](../docs/runbooks/public-demo-deployment.md).

## Recorded and live captures

The release capture shows actual browser-rendered screens. Screenshots contain only the approved synthetic portfolio data and permitted inventory metadata.

| View | Capture |
| --- | --- |
| Overview and review entry | [Overview](release-screenshots/01-overview.png) |
| Recorded Copilot answer | [Copilot](release-screenshots/02-copilot.png) |
| Versioned evidence inventory | [Documents](release-screenshots/03-documents.png) |
| Written-policy comparison | [Compliance](release-screenshots/04-compliance.png) |
| Exact statement comparison | [Financial risk](release-screenshots/05-financial-risk.png) |
| Captured MCP trace | [Agent operations](release-screenshots/06-agents.png) |
| Browser-local decision | [Demo review](release-screenshots/07-human-review.png) |
| Dark theme | [Dark overview](release-screenshots/08-dark-theme.png) |
| Mobile financial risk | [Mobile](release-screenshots/09-mobile.png) |
| Private browser journey | [Genuine grounded Copilot](release-screenshots/10-live-copilot.png) and [human-reviewed workflow](release-screenshots/11-live-reviewed.png) |
| Branded social asset | [Social preview](../apps/web/public/social-preview.png) |

The first static browser run exposed requests to unexported RSC prefetch filenames. The public build now follows the exported HTML directly and updates same-page selector URLs through browser history. The private build keeps its existing Next.js routing. A capture retry exposed refused static asset connections when two local browsers loaded concurrently against Python's default listener backlog. The test server backlog was increased, and all 13 cases passed with the chart-render check enabled.

## Security and artifact review

Gitleaks 8.30.1 was verified against its published archive checksum. The scan of 38 reachable commits across local refs included first-parent merge deltas. All 37 generic matches were reviewed. The findings were 18 source-inventory document identifiers and one source-code selection expression, with 18 occurrences repeated in merge history. No confirmed credentials were found in those matches. The 478-file reviewed source snapshot separately flagged the same 19 distinct generic matches. A separate scan of the generated public export found zero matches. The filename inventory identified 25 synthetic test PDFs and the developer placeholder environment template. The reviewed history paths contained no tracked model weights, source originals, private profiles or database dumps. A source scan provides evidence about the scanned snapshot and reachable history. [Gitleaks release](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1)

The public artifact keeps the approved synthetic workflow recordings, fictional customer records, and permitted inventory metadata. The Playwright boundary test issued direct requests to live application endpoints and verified they were unavailable. All six routes emitted HTML. The 55-file export contained no API route, PDF, credential-profile, model-weight or database dump paths. The local live service closed after the browser run, and the persistent development database volume was preserved. The full Linux-hosted Actions matrix and a Vercel-hosted browser run remain pending.

## Repository and release handoff

On December 4, 2026 the observed remote branches were `main` at `8f7af92` and `enterprise-frotend` at `60ec960`. Their merge base was `c1e26c7`. Main's four unique commits were `1de9e46`, `b2272cc`, `0158f58` and `8f7af92`. Its file tree matched the merge base. The frontend branch's two unique commits were `d0c9f9b` and `60ec960`. The read-only merge preview found no conflicts for these committed tips. The local `main` ref remained at `5f19541`, 31 commits behind its remote. Base release decisions on the current remote refs.

Keep the repository private. The static artifact is the proposed public surface. Git changes, deployment, tagging and publication remain with the owner. [PR draft](../docs/release/v1.0.0-pr.md) · [Release notes](../docs/release/v1.0.0.md)

## Changed files

The release changes are uncommitted on `enterprise-frotend`. The backend changes are limited to distribution metadata and its matching test in `pyproject.toml` and `tests/unit/test_package.py`. The frontend changes are under `apps/web`: Vercel and Next.js configuration, package metadata, the static-navigation helper and affected links, metadata and share assets, the Playwright configuration and its recorded tests. `.github/workflows/ci.yml` runs the recorded browser gate against the static artifact.

Documentation changes include `README.md`, `CHANGELOG.md`, `docs/roadmap.md`, the private and public runbooks, ADR 0028, the portfolio script, release notes and PR draft. The blank-secret private API example is `configs/local-live.env.example`. The release report and browser captures are under `reports/`.

## Operator gates

1. Review and commit the candidate changes, then open a normal PR from `enterprise-frotend` against `main`.
2. In **Actions → CI**, verify the workflow against the PR SHA. If needed, use **Run workflow** for the candidate branch or run `gh workflow run ci.yml --ref enterprise-frotend` with the owner's credentials. Review the required PostgreSQL, container, validation and static browser jobs for the exact SHA.
3. After owner approval and integration, verify **CI** on the resulting `main` SHA. `gh run list --workflow ci.yml --commit <integrated-sha>` identifies the matching run. Use `gh run watch <run-id> --exit-status` to verify its result.
4. Configure the private-repository Vercel integration and authenticate as the owner. Verify the deployed Git SHA and the recorded browser journey at the actual HTTPS address before publishing it.
5. Create the approved `v1.0.0` tag and GitHub release from the validated integrated commit after the deployment checks pass.

[Exact Vercel settings](../docs/runbooks/public-demo-deployment.md) · [Private execution](../docs/runbooks/local-full-stack-development.md) · [Recruiter and video scripts](../docs/portfolio-demonstration.md)
