# Deterministic financial calculations

## Field availability before formula selection

| Area | Task 401 contracts and available inputs | Boundary |
| --- | --- | --- |
| Subject and version | Customer and entity IDs, financial statement logical identity and explicit edition | A caller selects a specific edition. Sector observations and borrower records remain separate. |
| Period | Start, end, closing observation date, frequency, calendar or fiscal basis | Preserve the interval and the closing date. Adjacent compatible closing balances can supply an opening balance. |
| Amounts | Exact Decimal, currency, declared unit scale and optional original literal | Scale normalization preserves currency. |
| Balance sheet | Total debt, equity, assets, current assets and liabilities, cash, receivables and inventory | Total debt has its own field. Quick-asset restrictions and receivable eligibility are unrecorded. |
| Income statement | Revenue, gross and net income, reported operating income and explicit interest expense | Reported operating income supports a named analytical convention. A general EBIT identification is outside that definition. |
| Cash flow | Operating, investing and financing cash flow, capital expenditure | The records do not define cash available for debt service. |
| Contractual obligations | Facility version, borrower, currency, period and separately attributed principal and interest due | A selected schedule subtotal does not establish a borrower's full obligations. Personal gross income is unavailable. |
| Evidence | Governed synthetic references, verified document citations and reviewed coordinate mappings | Calculation requires compatible definitions and an exact trusted selection. Task 401C-R released zero typed real observations. |

## Registry v1

Each entry records its entity scope, field definitions, period rule, denominator policy, result unit and arithmetic version. The v1 basis is standalone commercial statements for sole proprietors' business accounts, small businesses, commercial entities and corporates. Individual financial snapshots and unsupported accounting definitions stay outside that scope. Policy credentials and formula bodies stay server-owned.

| Formula | Numerator | Denominator | Period and result |
| --- | --- | --- | --- |
| Debt to equity | Reported total debt | Closing total equity | Same observation date. Multiple. |
| Current ratio | Closing current assets | Closing current liabilities | Same observation date. Multiple. |
| Operating-income interest coverage | Reported operating income | Reported interest expense | Same interval. Multiple. EBIT equivalence is unasserted. |
| Gross profit margin | Reported gross profit | Reported commercial revenue | Same interval. Percentage points. |
| Net profit margin | Reported net income | Reported commercial revenue | Same interval. Percentage points. |
| Operating cash flow ratio | Reported operating cash flow | Closing current liabilities | Reported interval and matching close. Multiple. |
| Return on average assets | Reported net income | Arithmetic mean of opening and closing total assets | Reported interval with adjacent opening and closing observations. Percentage points. |
| Return on average equity | Reported net income | Arithmetic mean of positive opening and closing total equity | Same alignment. Percentage points. |

DSCR requires cash available for debt service and complete scheduled principal and interest obligations. DTI requires compatible personal gross income and complete periodic debt obligations. Quick ratio requires approved liquid-asset definitions with restrictions and receivable eligibility. These formulas return an unavailable result. The selected facility subtotal helper adds exact principal due and interest due only for an explicit compatible synthetic selection. It validates borrower, currency, interval, source attribution and duplicate facility or obligation identities. Its output covers the selected schedules only.

## Eligibility

The caller selects one closing edition and, for returns, one distinct compatible opening statement. Current and prior selections bind exactly to the same customer and entity and account currency. Stock values use the explicit observation date or the reported close when the observation date is omitted. An explicitly unknown observation date fails stock-based calculation. Flow inputs require explicit interval endpoints and supported reported lengths of 28–31 days monthly, 89–92 days quarterly, or 365–366 days annually. The earlier close must immediately precede the current interval. An interval opening snapshot must share basis and frequency. A matching prior point observation can supply the opening balance. The calculation never annualizes interim flows or returns. The strict v1 statement gate blocks any Task 401 validation issue on a selected snapshot, including issues outside the two arithmetic fields.

The PDF adapter rechecks the selected chunk against trusted retrieval scope and authoritative extraction history. It supports the governed three-column entity, named field and reporting-period table with one header and one exact matching entity/period row. The source must have unambiguous native or manual cell evidence and a supported exact currency literal. Footnotes, uncertain layouts and review-required runs stay out. The structured path carries the complete reverified observation, original coordinate, original literal, scope and mapping. It requires matching institution, standalone audited definition, compatible period, supported revision and explicit units. Published sector and economic measures stay outside borrower calculations.

The trusted caller must resolve source rights, reverify current evidence and grant the exact selection fingerprint. The access set and verification grants are internal typed values. A client cannot set them through a formula request. Any Internal source or document/dataset derivative makes the result Internal. Evidence access and export approval are distinct. Scope denials return metadata-only results without identifying operands, periods, editions or subjects.

## Arithmetic and audit record

`Amount` bounds the original input to an absolute value below 10^18 with up to six decimal places and a declared scale from units through billions. Its scale normalization is exact and preserves currency. Use Decimal precision 50, ROUND_HALF_EVEN, and exponent bounds of −100 and +100. Monetary operands can reach almost 10^27 normalized units. The smallest nonzero supported input is 0.000001 unit. Trap invalid arithmetic, division by zero and overflow. Validate zero denominators before division and return undefined. Negative revenue, interest expense or current liabilities conflict with the selected statement basis. Negative equity produces a not-meaningful result. Preserve meaningful signed earnings, cash flows and zero numerators.

Computed percentage entries store percentage points. The engine multiplies the numerator by 100 before division. Raw values keep the defined arithmetic precision. The display value rounds to two decimal places with ties to even. Serialization uses decimal strings. Fractional ratios can be nonterminating. `CalculationResult` stores the exact operands, their original evidence, normalized values, role, source edition and period. Authorized replay identity hashes sorted compact ASCII JSON over the subject, selected snapshots, formula version and arithmetic policy. Exact snapshots reproduce the same identity and values. The caller can retain the controlled audit record separately from the metadata-only diagnostic.

## Risk and tool handoff

Task 406 can consume the eight versioned calculated results together with status, scope, currency, original periods and evidence limitations. Ratios on incompatible time windows or accounting definitions need explicit comparability rules. Undefined, withheld and unavailable outcomes cannot substitute for a numeric risk input. No real SBP input has qualified.

A future MCP boundary can accept a registered formula identity/version and authorized selection identifiers. The service resolves access, chooses exact immutable records, revalidates operand evidence and calls `calculate_ratio`. The server fixes arithmetic and derives classification. Tool responses use a metadata-only view unless the caller can receive the detailed record. Persistence remains an in-memory calculation decision. [ADR 0022](../adr/0022-deterministic-financial-calculations.md) · [Reference evaluation](../../reports/financial-calculation-evaluation.md)
