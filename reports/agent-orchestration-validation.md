# Task 502 agent orchestration validation

Task 502 integrates LangGraph 1.2.25 with the official MCP SDK 2.3.0. The supervisor coordinates sequential research, financial and compliance specialists under fixed permissions and budgets. All specialist operations execute through the existing MCP tools. Reports pause for a scoped human reviewer and carry their original evidence and calculation records. [Architecture and integration interfaces](../docs/architecture/26-multi-agent-orchestration.md)

## Model routing

Four fixed objectives were evaluated with the existing local Qwen 2.5 1.5B bundle. The deterministic baseline chose the requested first specialist on two of four. The genuine model chose the expected first specialist on three of four and produced a valid constrained response in all four. Each run retained the same three typed subtasks. An injected model output with tool arguments was rejected and the deterministic plan was used.

| Objective priority | Expected | Deterministic | Qwen | Model seconds |
| --- | --- | --- | --- | ---: |
| Explicit compliance priority | Compliance | Compliance | Compliance | 9.945 |
| Ratios and indicators first | Financial | Research | Compliance | 9.684 |
| Policy and gaps first | Compliance | Research | Compliance | 9.645 |
| Explicit research priority | Research | Research | Research | 6.740 |

This small sample supports retaining deterministic routing as the default. An allowed model choice affects order only. It cannot add a specialist, tool argument, access grant or pending review decision.

## Workflow results

| Workflow | Outcome | MCP calls | Observed seconds |
| --- | --- | ---: | ---: |
| Research | Verified 2.50% synthetic reserve floor from the granted document version | 3 | 16.584 |
| Financial | Eight exact ratios, synthetic indicators and a draft approved by a separate reviewer | 3 | 20.855 |
| Compliance | Comparison, gap assessment and a draft rejected by a separate reviewer | 3 | 14.603 |
| Integrated | All three specialists, two preserved draft reports and approval after the MCP session closed | 9 | 23.616 |

Each latency is one observed start-to-completion or start-to-pause sample. The research and integrated samples reuse one initialized MCP and Qwen session after disposable database setup. The financial and compliance samples include stdio startup and cleanup. The exact review receipt for the integrated run was recorded after MCP shutdown and the tool-call count stayed at nine.

The controlled tests rejected an unissued financial selection, a foreign-scope reader, an unauthorized reviewer, a modified draft digest, a stale checkpoint, a replayed review and a research page returned with the wrong physical page number. The unsupported-loan request consumed zero tool calls. A one-call budget stopped further dispatch after the first allowed call. A routing budget of one stopped before any tool call. Error payloads preserve safe codes in the trace.

A financial call trace includes `agent=financial`, `action=invoke_tool`, `tool=calculate_financial_ratios`, the workflow and MCP execution IDs, UTC timestamps and elapsed milliseconds. The separate `request_review` trace is paused and carries the review-required flag. The final `record_review` event identifies approval or rejection without exposing excerpts or financial operands.

## Reproduction

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest tests/unit/test_workflows.py -q --no-cov
python -m pytest tests/integration/test_agent_postgres.py --database --require-database -q -s --no-cov
python -m scripts.evaluate_agent_routing --root models/task306
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
python scripts/validate_container.py --image bankintel-ai:task502-verified
git diff --check
```

The disposable Linux service adds `--database-service`. The genuine grounded-answer demonstration uses the existing local model with `TEST_WORKFLOW_QWEN_ROOT` set. [Local development procedure](../docs/runbooks/agent-workflow-development.md)

## Final validation

| Check | Windows, Python 3.11.9 | Linux, Python 3.11.18 |
| --- | ---: | ---: |
| Unit tests passed | 491 | 491 |
| Unit coverage | 90.15% | 90.01% |
| Disposable PostgreSQL integration cases | 70 | 70 |
| Full suite passed | 561 | 561 |
| Full application coverage | 92.35% | 92.24% |
| Required skips | 0 | 0 |

Both platforms passed pip consistency, Ruff lint and format, mypy, banking corpus checks and the existing migration chain. The initial validation found that checkpoint serialization returned lists for tuple-valued state and that SDK fixtures needed an explicit content array. The workflow now normalizes checkpoint lists at its typed boundary and the fixtures conform to the SDK result schema. The final unit and PostgreSQL suites passed.

The standard application container passed liveness, readiness, ingestion worker and clean shutdown checks against disposable PostgreSQL. Runtime, Windows and Linux development, and optional embedding dependency audits reported zero known vulnerabilities. The development volume `bankintel_postgres_data` retained its identity.

## Release scope

The GitHub connector and CLI returned no workflow runs for baseline commit `08c86779ffa6b269c54c8e21941115cd5ecb3895`. The Task 502 candidate is an uncommitted working tree.

The scoped service interfaces are ready for an authenticated frontend adapter. Checkpoints and evidence remain process-local. Phase 5 acceptance is scoped to controlled synthetic analysis with human review. Production identity, restart recovery and live banking evidence eligibility remain separate concerns.

## Changed files

- `src/bankintel/orchestration/` contains the LangGraph topology, specialist permissions, validated MCP client boundary, constrained router, and protected workflow service.
- `src/bankintel/generation/runtime.py` adds the fixed local routing grammar.
- `tests/unit/test_workflows.py`, `tests/integration/test_agent_postgres.py`, and `scripts/evaluate_agent_routing.py` reproduce the workflow and routing checks.
- `pyproject.toml` and the Linux and Windows constraint files pin the optional workflow and development environments.
- The README, roadmap, ADR 0025, architecture, runbook, and this report document the handoff. [ADR 0025](../docs/adr/0025-bounded-workflow-review.md)
