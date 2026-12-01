# Banking intelligence services

Task 404 closes the banking intelligence implementation phase with five internal, read-only functions. Returns are immutable and use the existing banking identity, evidence, and calculation contracts. Analysts must review all findings, including aligned requirements and indicators within a synthetic threshold.

| Function | Request input | Server-owned input |
| --- | --- | --- |
| `compare_policy_requirements` | `ComparisonRequest` and one exact policy requirement version ID | `TrustedComplianceScope` |
| `assess_compliance_gaps` | `ComparisonRequest` | `TrustedComplianceScope` |
| `calculate_financial_ratios` | `FinancialAnalysisRequest` | `TrustedRiskScope` |
| `assess_financial_risk` | `FinancialAnalysisRequest` | `TrustedRiskScope` |
| `create_analytical_report` | One of the two typed requests | The matching trusted scope |

Each trusted scope contains only exact records already selected and authorized by the calling service. A future Task 501 tool adapter should accept selectors, a requested comparison date and target, or the deterioration flag. The adapter must derive access and resolve source selections independently from the request. Records, review grants, registries, and calculation or report results belong to the server boundary. Missing, ambiguous, and unauthorized explicit selectors all raise the same diagnostic. Callers must enforce the report's access and existing source-use restrictions before display or export.

## Written policy comparison

The input identifies a versioned regulatory obligation or a Task 403 extraction result. The target is an explicit customer category and product where required. The service compares the literal written action and modality within the authorized document editions at the requested date. Known future starts and exclusive ends are respected. Unknown starts require review. An unknown effective end remains unknown for the explicitly selected edition.

Comparisons match exact literal actions after case and whitespace normalization. Approval recipients must match literally. Thresholds compare their dimensions, currency, normalized monetary scale, operator direction and strictness. Integers account for the equivalence of a strict boundary and the adjacent inclusive boundary. Opposite comparator directions require review. Review frequencies compare in their original unit. Fixed deadlines compare calendar dates. Relative reporting deadlines require the original Task 403 trigger and an exact matching trigger and duration unit in a server-bound written policy schedule.

Finite category or product mismatches apply only to the supplied target. A confirmed regulatory duty outside that target is marked `not_applicable`. The absence of an authorized matching policy in force at the selected date is described as missing evidence. Different written modalities and competing selected policy requirements can produce a conflict. Configurations with material exceptions, unresolved references, unsupported schedules, ambiguous scope, or unassigned legal meaning require review. Task 403 outputs require a trusted review grant bound to the entire verified extraction by `extraction_review_key` before a supported synthetic extraction is compared. The extraction disposition, qualifiers, citations, authority, scope, and source version survive in the report.

These fields describe written controls at one selected date and target. Operational performance, legal applicability, relative authority, retention interpretations and giving effect to an exception require separate human judgment.

## Financial risk indicators

An authorized financial selection binds a fictional customer and exact closing and optional opening statement snapshots. The service uses all eight Task 402 formulas for current ratio, debt to equity, operating income interest coverage, gross margin, net margin, operating cash flow ratio, return on average assets and return on average equity. The calculation results retain exact operands, reporting periods, currency, selected statements, calculation identities and original evidence. Missing, incompatible, undefined, and nonmeaningful calculations retain their underlying statuses and diagnostics.

The immutable registry uses exact Decimal cutoffs. The default configuration is `synthetic-risk-v1`. The rule consumes the full precision ratio value before display rounding.

| Synthetic rule | Signal |
| --- | --- |
| Current ratio | Below 1× |
| Debt to equity | Above 2× |
| Operating income interest coverage | Below 1.5× |
| Gross margin | Below 15% |
| Net margin | Below 5% |
| Operating cash flow ratio | Below 1× |
| Return on average assets | Below 2% |
| Return on average equity | Below 5% |
| Optional net margin deterioration | Previous margin exceeds current margin by more than 5 percentage points |

The deterioration rule requires adjacent supported periods of the same frequency, basis, currency, and accounting convention, with distinct statement identities and valid margins. Rule access remains limited to synthetic observations. Ratios deferred by Task 402 are outside this registry. The thresholds are portfolio examples for analyst interpretation.

## Reports

Reports carry a deterministic identity derived from the scoped result and original request, including the applicable risk registry when relevant. Reports retain referenced source classifications and use the highest applicable restriction. Internal policy requirements remain Internal even when cited evidence is Public. Document evidence carries authoritative citations and synthetic records carry stable fixture references. Reports also carry exact calculations, limitations, missing information, human-review status, and a deterministic text summary. Task 404 uses in-memory production of reports and existing versioned provenance. [Integrated validation](../../reports/phase-04-banking-intelligence-validation.md)
