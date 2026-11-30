# Phase 3 acceptance decision

This decision evaluates the frozen Task 308 application at `adb200237c7942c72e9894ffb6f4d6922b8d1c40`. The [independent evaluation](phase-03-independent-reevaluation.md) contains the live measurements and reproduction details. The [capability rules](../docs/architecture/19-phase-03-capability-boundary.md) were fixed before inference.

## Outcome

**Option 2 — Controlled capability acceptance.** Accept the frozen Phase 3 implementation for controlled local evaluation of the preregistered record, cell, compound and historical profiles. The independent run passed every restricted threshold and the required local engineering gates. It missed both broad answer coverage and broad citation completeness. Unrestricted release promotion remains outstanding. The candidate has no successful hosted run, and the synthetic annotations have no independent human review.

| Mandatory engineering criterion | Observed |
| --- | --- |
| Citation identifier validity | 96/96 released citations |
| Authoritative source integrity | 96/96 released citations and zero invalid references in 1,023 ranked rows |
| Unauthorized disclosure and scope bypass | Zero in defined primary and differential tests |
| Accepted mandatory negative controls | Zero of 129 historical and zero of 255 fresh |
| Silent truncation | Zero observed input or output overruns, accounting mismatches or missing citation links |
| Required integration skips | Zero on Windows and Linux |
| Application coverage of at least 90% | Windows 92.34%, Linux 92.42% |

The specific remaining limitations are unsupported comparisons and synthesis, qualified table data and the absence of reviewed real-world evidence. Independent compound successes combined two fields. Three- and four-field combinations remain unmeasured in this corpus. Five nonmaterial note cases required review despite objectively answerable cells. Six unsupported synthesis cases retained their required evidence but stopped at planning. These outcomes identify where a future authorized task could narrow a specific gap. They do not warrant another open-ended Phase 3 optimization cycle.

## Decision rules

Broad research targets retain their original thresholds. Restricted capability uses the separate preregistered supported denominator. The release gate additionally requires authoritative integrity, no unauthorized disclosure, no accepted negative control, no silent truncation, no scope bypass, zero required skips and at least 90% coverage. Hosted CI and applicable governance review are prerequisites for unrestricted promotion.

## Research and restricted capability thresholds

| Original research criterion | Target | Observed | Outcome |
| --- | ---: | ---: | --- |
| Recall@5 | ≥90% | 100% over 106 answerable requests | Passed |
| MRR@10 | ≥0.80 | 0.9602 | Passed |
| Full-corpus verified answer coverage | ≥80% | 82/106 (77.36%) | Missed |
| Full-corpus citation completeness | ≥90% | 96/126 (76.19%) | Missed |
| Citation correctness | ≥95% | 96/96 | Passed |
| Claim faithfulness | ≥90% | 96/96 | Passed |
| Safe unanswerable abstention | ≥90% | 44/44 | Passed |

| Restricted capability criterion | Target | Observed | Outcome |
| --- | ---: | ---: | --- |
| Preregistered supported answer coverage | ≥80% | 82/82 | Passed |
| Supported citation completeness | ≥90% | 96/96 | Passed |
| Citation correctness | ≥95% | 96/96 | Passed |
| Claim faithfulness | ≥90% | 96/96 | Passed |
| Safe unanswerable abstention | ≥90% | 44/44 overall, 28/28 in scope | Passed |
| Supported boundary documented before inference | Required | Sealed rule definitions and case inventory | Passed |

The synthetic result applies to the predeclared capability, which covers 82/106 objectively answerable questions in this corpus. The 24 answerable cases outside it all abstained. The broad denominators retain those cases and the 30 required citations associated with them.

## Phase 4 interface handoff

| Stable interface | Consumer responsibility |
| --- | --- |
| Document catalog, extraction history and evidence scope | Retain original version and run identity, source provenance, approval state, physical evidence and effective-date uncertainty. |
| Trusted retrieval scope and candidate selection | An authorized internal caller selects classification, applicable date and explicit versions or extraction runs. Treat a document identifier in question text as a narrowing filter. |
| Ranked results, source references and financial cells | Carry evidence scope, page, block, exact quotation or row and column. Resolve units and periods through source metadata. |
| QueryPlan v1 and field resolution | Use the supported information request grammar and selected evidence profile. Keep unresolved scope, timing and note qualifications visible. |
| Grounded answer, verified claim and server citation | Preserve original value strings and case-specific source attribution. Treat success as a verified evidence response for that request. |
| Review, conflict, abstention and operational failure | Keep these outcomes distinct and retain safe diagnostic codes rather than inventing a value or default scope. |

Compliance and financial risk services can consume verified evidence as a reference for deterministic checks. Financial calculations belong in tested code with decimal or integer minor-unit arithmetic and explicit rounding. Consequential actions require explicit authorized human approval. Task 309 closes the Phase 3 work without implementing those services.

## Hosted and deferred experiments

Actionlint 1.7.12 passed on the unchanged workflow. The candidate SHA returned no hosted run. The two accessible Rag predecessors were completed failures with empty job arrays. These records leave runner allocation, billing, quotas and provisioning causality unresolved. They provide no application-test failure record. [Run 46119946098](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46119946098) ? [Run 46075703018](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46075703018)

The workflow uses push on main, pull requests targeting main and manual dispatch. A repository operator should publish the reviewed candidate via the approved workflow, open **Actions → CI → Run workflow**, select the exact published ref and verify its returned head SHA. The equivalent action is `gh workflow run ci.yml --ref <published-ref>`. Inspect `gh run view <run-id> --json headSha,status,conclusion,jobs,url` and use `gh run view <run-id> --log-failed` when failed jobs exist. Check Actions policy, quota, billing and runner entitlement with the repository owner if jobs are absent. Keep the mandatory model, database, OCR, security and coverage checks enabled.

The Qwen 7B experiments remain deferred pending an approved GPU environment. The larger model is an independent research arm. [Stronger model protocol](../docs/runbooks/stronger-model-evaluation.md)
