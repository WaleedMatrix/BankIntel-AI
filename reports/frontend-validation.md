# Task 601 frontend validation

The BankIntel AI workstation runs locally against a governed demonstration snapshot. It includes 30 fictional customers across two reporting periods, 24 synthetic policy comparisons, 11 inventory rows and four recordings spanning all eight registered MCP tools. Eight inventory rows are eligible and three are withheld. The SBP catalog record exposes only permitted inventory metadata.

## Analyst journeys

- **Evidence lookup.** Start Analysis opens Copilot. The Cedar reserve example returns its original, verified 2.50% claim. The source action opens physical page 1 with the extraction-run and block identity. An unsupported request abstains.
- **Financial analysis.** Select a fictional customer and compare two reported balance sheets. Inspect a ratio for its reported value, exact operands, formula version, statement identifiers and source record. The report includes analysis limitations.
- **Written policy.** Select a synthetic scenario and compare the filed obligation and internal policy. Missing policy, unknown dates and conflicts remain visible. The report requires analyst review.
- **Orchestration.** Inspect actual supervisor and specialist events, play the recording, expand an MCP invocation and open its draft. Approval, reset and rejection operate in the local demonstration. The recorded historical outcome remains visible.
- **Source controls.** Filter the inventory, open an eligible source and change the physical page. Withheld records display metadata and the withholding reason.

## Browser captures

Captured in Microsoft Edge from the local production build. Desktop captures use a 1440 × 1000 viewport. The mobile capture uses a 412 × 900 viewport.

| View | Screenshot |
| --- | --- |
| Overview | [Intelligence overview](frontend-screenshots/01-overview.png) |
| Copilot | [Recorded answer](frontend-screenshots/02-copilot.png) |
| Documents | [Evidence catalog](frontend-screenshots/03-documents.png) |
| Compliance | [Written-policy comparison](frontend-screenshots/04-compliance.png) |
| Financial risk | [Statement comparison](frontend-screenshots/05-financial-risk.png) |
| Operations | [Workflow trace](frontend-screenshots/06-agents.png) |
| Review | [Human checkpoint](frontend-screenshots/07-human-review.png) |
| Dark theme | [Dark overview](frontend-screenshots/08-dark-theme.png) |
| Mobile | [Financial risk on mobile](frontend-screenshots/09-mobile.png) |

### Visual refinement

The initial inspection found excess space in the overview chart, a weak introduction on the Copilot page and insufficient distinction between agent route stages. The first refinement increased the chart area, made the Copilot introduction its visual anchor, refined the brand treatment and gave agent stages explicit states. Catalog filters, customer search and policy summary counts made recorded data easier to navigate.

The next refinement addressed trace wrapping on narrow screens, made the draft actions easier to reach and repaired the command-search accessible name. The workflow smoke test was narrowed to the opened trace disclosure. The browser suite checks each route at 1920, 1440, 1280, 1024, 768, 412 and 320 pixels, and checks both themes with axe.

## Local validation commands

Frontend commands run from `apps/web` with Node.js 22.17.1, npm 10.9.2 and Microsoft Edge 158.0.4370.45.

```powershell
npm ci
npm run lint
npm run typecheck
npm run build
npm audit --audit-level=high
$env:BANKINTEL_BROWSER = "msedge"
$env:BANKINTEL_SCREENSHOTS = (Resolve-Path ../../reports).Path + "/frontend-screenshots"
$env:NEXT_TELEMETRY_DISABLED = "1"
npm test
```

The tests use a short-lived production server bound to the loopback interface. They cover navigation, evidence access, data selection, original value inspection, workflow playback, local review, viewport overflow, accessible names, keyboard focus and persisted theme choice. Browser automation and screenshots are scoped to the local Edge engine. Automated rules cover a subset of WCAG 2.2 AA and do not establish conformance or replace a screen-reader audit.

| Frontend check | Result |
| --- | --- |
| Clean lockfile installation | Passed. npm installed 410 packages and reported zero vulnerabilities. The pinned ESLint 9 development dependency emitted a version-support deprecation warning. |
| ESLint and TypeScript | Passed |
| Next.js production build | Passed for all six application routes |
| Playwright in Microsoft Edge | 12 passed, including the screenshot capture |
| Responsive checks | All six routes fit all seven declared viewport widths |
| Automated accessibility | Zero axe violations across the six routes in both themes |
| Browser console and network checks | Zero console errors or external page requests across the six route scans |

Backend commands run from the repository root with the existing Python 3.11 environment.

```powershell
python -m ruff check scripts/export_frontend_demo.py scripts/record_frontend_workflows.py
python -m mypy src migrations scripts
python -m pytest tests/unit/test_banking_intelligence.py tests/unit/test_workflows.py tests/unit/test_mcp_tools.py --no-cov -q
$env:TEST_WORKFLOW_QWEN_ROOT = (Resolve-Path models/task306).Path
python -m scripts.record_frontend_workflows "$env:TEMP/bankintel-frontend-workflows-final.json" -q
python -m scripts.export_frontend_demo --recordings "$env:TEMP/bankintel-frontend-workflows-final.json"
git diff --check
```

The backend regression command passed 65 tests. The genuine recording checks passed 2 tests, using the existing local Qwen bundle and disposable PostgreSQL. The registered MCP calls completed across research (3), financial (3), compliance (3) and integrated (9). The integrated draft paused and the original test resumed it using an authorized reviewer and matching digest. The separate compliance recording preserved the actual rejection. The existing development volume remained present after the checks. The npm dependency audit reported zero vulnerabilities.

The captured runs used deterministic routing. Qwen supplied the verified research answer. Snapshot SHA-256: `75d1058520e8ea0f6bb68447ab3ed522a7f6e82dde53dcb5ce9f7761d850f91d`.

The captured environment is Windows. Hosted CI, deployment, the full backend suite and cross-browser screen-reader validation remain unverified for Task 601. [Frontend architecture](../docs/architecture/27-enterprise-frontend.md)
