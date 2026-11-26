# Phase 1 foundation validation

Validation date is 2026-11-26. Task 005 reviewed the four accepted ADRs and the application, tests, migrations, Compose, Dockerfile and CI implementation. The ADRs remain consistent when read in sequence. ADR 0004 extends ADR 0002's original Windows packaging scope to Linux. Task 005 adds documentation only and retains version 0.1.0.

The starting checkout was clean on `main` at `ed35c52bce50e2f22ae01c8c8029a64a7945e290` and aligned with `origin/main`. The short history is `bf05bef` (repository), `31b07d4` (Python and API), `7f89be8` (persistence), and `ed35c52` (CI and containerization).

## Task 005 local evidence

The host was Windows 11 Pro x64, build 26300, with CPython 3.11.9 in the existing virtual environment, pip 26.3, Ruff 0.17.6, MyPy 2.4.1, Pytest 9.2.0, pytest-cov 7.1.0 and coverage.py 7.17.5. Docker Desktop 4.99.0 used Engine 29.9.3 on Linux amd64 and Compose v5.7.0. The Linux test and runtime image used CPython 3.11.18. PostgreSQL reported 17.12, and the database tests asserted pgvector 0.8.7.

Windows commands shown with `python` were invoked through `.\.venv\Scripts\python.exe`.

| Check | Command or evidence | Result |
| --- | --- | --- |
| Windows package resolution | `python -m pip install --dry-run --ignore-installed -c constraints-windows-py311.txt --build-constraint constraints-windows-py311.txt -e '.[dev]'` | Clean resolution and editable metadata passed. The existing virtual environment was reused for tests. Fresh Windows installation is supported by hosted evidence below. |
| Installed dependencies | `python -m pip check` | No broken requirements on Windows and in the fresh Linux test environment. |
| Lint, formatting and typing | `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src migrations scripts` | All passed. MyPy checked 18 source files. |
| Windows unit, API and PostgreSQL cases | `python -m pytest --database --require-database --cov=bankintel --cov-report=term-missing -rs` | 33 passed, zero skips. 22 unit, six API integration and five PostgreSQL integration cases. |
| Application coverage | Same full-suite command with branch coverage enabled in `pyproject.toml` | 114/114 statements and 8/8 branch outcomes in `src/bankintel`. Migrations, scripts and tests are outside this coverage scope. |
| DB migrations and pgvector | Full suite, then `python -m alembic heads` and `python -m alembic current` on the development database | Disposable upgrade, downgrade and re-upgrade passed. Base retained pgvector. Cosine distance query and transaction commit/rollback passed. Development database matched `0001_enable_vector (head)`. |
| DB health and host API | `docker compose config --quiet`, `docker compose ps db`, `docker compose exec -T db pg_isready -h 127.0.0.1`, then `python -m uvicorn bankintel.main:app --loop asyncio:SelectorEventLoop --port 65347` | Development DB healthy. Loopback HTTP GETs to `/health/live` and `/health/ready` both returned 200. The full suite also verified readiness 503 and independent liveness with an unreachable DB. |
| Image build and runtime installation | `docker build --platform linux/amd64 -t bankintel-ai:validation .` and `python -u scripts/validate_container.py` | Build passed. The smoke script verified the installed 0.1.0 wheel, UID and GID 10001, exclusion of development dependencies and separate disposable database roles. |
| Container health, production docs and shutdown | Same smoke command | Liveness and readiness returned 200. Swagger, ReDoc and OpenAPI returned 404. Alembic verified head. Shutdown completed with exit 0 and the disposable project cleaned up. |
| Python vulnerability audits | `python scripts/audit_dependencies.py constraints-windows-py311.txt` and `python scripts/audit_dependencies.py constraints-windows-py311.txt --dev` | No known vulnerabilities reported. pip-audit noted the absence of artifact hashes. Linux audit evidence comes from hosted CI. |
| Secrets and storage | `git check-ignore -v .env .venv/`, `git ls-files -- .env .venv`, `docker volume inspect bankintel_postgres_data --format '{{.Name}} {{.CreatedAt}}'` | Both paths ignored and untracked. The image smoke check confirmed no `/app/.env` or password entries in image configuration. The named development volume retained its identity and creation timestamp. |

### Local Linux reproduction

A disposable Linux amd64 container used the pinned Python slim base and a read-only checkout mount. It copied source, tests, migrations and the package build inputs into temporary container storage. The host started only `db` using `docker compose -p <unique-project> -f compose.validation.yml up -d --wait db`, supplying generated credentials privately. The test container joined that project's network and received `TEST_POSTGRES_PASSWORD`. The database fixture verified the disposable server marker. Cleanup used `docker compose -p <unique-project> -f compose.validation.yml down`.

Commands inside the Linux container after staging the checkout:

```bash
python --version
python -m venv /tmp/venv
. /tmp/venv/bin/activate
python -m pip install -q pip==26.3
python -m pip install -q -c constraints-linux-py311.txt --build-constraint constraints-linux-py311.txt -e '.[dev]'
python -m pip check
python -m pytest --database --require-database --database-service --cov=bankintel --cov-report=term-missing -rs
```

The fresh Linux install and full suite passed. All 33 tests passed with zero skips, including five PostgreSQL cases. Coverage was 114/114 statements and 8/8 branch outcomes.

## Task 004 hosted evidence verified in Task 005

[CI run 45733764627](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/45733764627) completed successfully on `main` for commit `ed35c52bce50e2f22ae01c8c8029a64a7945e290`. Hosted evidence applies to that committed baseline. Task 005 documentation remains local. The GitHub repository is private.

| Hosted job | Verified result |
| --- | --- |
| [Quality and dependency audit](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/45733764627/job/139621928447) | Passed. Fresh pinned Ubuntu setup, quality checks and both Linux Python audits passed. No known vulnerabilities were reported. |
| [Windows unit and API](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/45733764627/job/139621928399) | Fresh pinned installation on windows-2025 and Python 3.11.9. 28 passed, five database cases deselected, 95.08% combined coverage. |
| [Linux unit and API](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/45733764627/job/139621928579) | Fresh pinned installation on ubuntu-24.04 and Python 3.11.18. 28 passed, five database cases deselected, 95.08% combined coverage. |
| [PostgreSQL integration](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/45733764627/job/139621928464) | Ubuntu and Python 3.11.18. The required database step ran with `--database --require-database`. All five passed and 28 other tests were deselected. |
| [Application container](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/45733764627/job/139621928153) | Passed the Ubuntu production-mode smoke check. |

Verification commands used authenticated GitHub CLI access.

```text
git status --short --branch
git log -8 --oneline
git rev-parse HEAD
git remote -v
gh repo view --json url,isPrivate,defaultBranchRef
gh run list --workflow ci.yml --limit 4 --json databaseId,headSha,headBranch,conclusion,status,url
gh run view 45733764627 --json url,headSha,conclusion,jobs,createdAt
gh run view 45733764627 --job 139621928399 --log
gh run view 45733764627 --job 139621928579 --log
gh run view 45733764627 --job 139621928464 --log
gh run view 45733764627 --job 139621928447 --log
gh api repos/WaleedMatrix/BankIntel-AI/actions/workflows/ci.yml --jq '{path,html_url,badge_url,state}'
gh api repos/WaleedMatrix/BankIntel-AI/branches/main --jq '.protected'
gh api repos/WaleedMatrix/BankIntel-AI/rules/branches/main --jq 'map(.type)'
gh api repos/WaleedMatrix/BankIntel-AI/branches/main/protection --silent
```

The branch endpoint returned `false` for `protected`. Rules and detailed protection endpoints returned HTTP 403 and indicated a repository-plan requirement. Required merge checks are therefore a tracked governance gap. See [TD-04](../docs/technical-debt.md).

## Documentation and acceptance

`git diff --check` passed. A local Markdown parser resolved all 26 internal links across 15 Markdown files. Mermaid 10.9.3 parsed all five diagrams in headless Edge. A targeted credential-pattern and whitespace check passed on all ten changed Markdown files, including untracked additions. Commands in the runbook were checked against the application, CLI options, migration configuration and CI. Setup and shutdown instructions preserve the existing development database. The existing Windows environment and already-running development database were reused.

Final Git status is `main...origin/main`, with `README.md` modified and nine new untracked Markdown files. The Task 004 commit remains HEAD.

Accept Phase 1 as a validated portfolio foundation, retaining the [technical debt register](../docs/technical-debt.md) as the record of remaining gaps. This recommendation covers engineering acceptance for the current scope. Hosted enforcement, runtime security controls and production operational assurance require separate work.
