# Banking domain foundation

Task 401 establishes frozen, strict contracts under `bankintel.banking` and reproducible local synthetic verification. The document catalog, extraction history, scope resolver and verifier remain the authoritative interfaces. [Phase 3 capability boundary](19-phase-03-capability-boundary.md)

| Module | Responsibility |
| --- | --- |
| `identity` | Typed customer, entity, period, statement, facility, regulation, obligation, policy, requirement and finding keys, version editions and replay conflict checking |
| `quantities` | Monetary amounts, percentage points, ratios, counts and durations |
| `parties` and `periods` | Fictional display names, customer categories, registered entity, reporting currency and explicit calendar or fiscal periods |
| `statements` and `facilities` | Attributed statement lines, contractual facility terms and reporting-period debt service |
| `requirements` and `findings` | Fictional obligation and policy versions, applicability, review, exceptions and provisional analytical output |
| `evidence` and `validation` | Source attribution, authoritative document binding and safe financial diagnostics |

## Identity and quantities

Logical identity hashes a sorted, compact ASCII JSON representation of namespace, kind and assigned record key. A version identity hashes the logical ID and explicit edition under a separate version domain. Replay hashes the canonical JSON representation of each frozen record. Reusing an identity with different record bytes raises `conflicting_identity_reuse`. Identities use assigned keys independent of display names. The generator namespace reserves examples for fictional records. There are no government identifiers, account numbers, addresses or protected attributes.

Amounts accept exact decimal strings in JSON, with an absolute magnitude below 10^18 and at most six decimal places. Binary floating-point and nonfinite values fail validation. Serialization retains significant trailing zeroes and preserves the original source literal separately. Unit, thousand and million convert to base units exactly in an isolated decimal context. Currency codes are explicit within a bounded initial vocabulary. No rounding or exchange rates apply. Percentage points preserve the displayed percentage scale, ratios are dimensionless, counts are bounded integers, and durations include a named unit. Dates reuse the document contract with explicit known, unknown and not-applicable states.

## Customer, statements and facilities

Each statement has one customer, entity, reporting currency, period and edition. Point-in-time statements require assets, liabilities and equity. Annual, quarterly and monthly snapshots also require revenue, net income and operating cash flow. Remaining lines are optional. Missing lines and reported zero are distinct. A statement snapshot can contain income and cash-flow values for the interval and closing balance-sheet values. A point-in-time statement accepts balance-sheet lines only. Period IDs preserve date endpoints, fiscal labels and measurement basis. Identical years alone convey no compatibility.

The balance-sheet vocabulary separates interest-bearing debt from total liabilities. Cost, operating expense, interest and capital expenditure use positive magnitudes. Net income, equity, tax and cash movement can be negative. Six exact accounting checks cover the accounting equation, asset/liability components, gross profit, operating income and signed net cash movement when all operands are present and compatible. Capital expenditure is a separate disclosure. Net cash movement sums the three cash-flow classifications. The validator emits field names and stable codes for incompatible currency or period, incorrect customer/borrower, duplicates, missing fields, inconsistent totals, invalid signs, reversed dates and conflicting provenance. It never repairs inputs.

Facilities preserve principal and outstanding balance, origination and maturity facts, payment frequency and nominal or effective annual contractual rate. Debt-service input preserves principal and interest separately for an explicit period. An absent debt-service record and explicitly zero payments are distinct. Facility amounts use their own denomination. A later consumer needs an explicit currency policy to combine them with customer statements.

## Requirements and findings

Regulatory and policy records carry separate IDs and parent document versions. Fictional issuing authority, jurisdiction, required or prohibited action, applicability, threshold operator and unit, review cadence, dates, exceptions and source references stay explicit. An effective end is exclusive. Unknown and inapplicable values have distinct states. Policy records preserve escalation authority and whether a record describes intent, documented control or an implementation observation. The synthetic corpus includes aligned, restrictive, conflicting, missing, differently scoped and review-required examples as authored scenario dimensions. Findings carry a subject, rule version, evidence, calculation references, explanation and limitations, with provisional, insufficient-evidence or review-required status and a mandatory human-review flag.

## Authoritative evidence

A structured synthetic source carries a dataset and version, record key and classification. A document source carries the existing server-owned citation and literal field association. The bridge requires explicit selected document/extraction versions and trusted scope, calls the authoritative retrieval recheck, and resolves the exact governed fact. It rejects conflicting or qualified tables and mismatched citations. Verified monetary binding requires an unambiguous currency, exact value, unit scale and original literal. A bare dollar symbol leaves currency unresolved. Statement and facility validation checks field compatibility and refuses a public parent with Internal evidence. A deserialized document reference requires an authorized recheck before use. The synthetic marker supplies provenance and does not grant export rights.

## Task 402 handoff

Use `FinancialStatement`, `LoanFacility`, `ReportingPeriod`, `Amount` and the validation result as the calculation input boundary. A future calculation specification should preserve evidence and version IDs, define sign handling and rounding, record unavailable inputs, and declare explicit denominator policies.

| Candidate calculation | Document the required inputs and convention |
| --- | --- |
| Debt service coverage | Define cash available for debt service and contractual principal and interest for the same interval. An operating-income proxy requires a separately approved convention. |
| Debt-to-equity | Define which debt instruments qualify and how zero or negative equity is handled. |
| Current and quick ratios | Define closing current liabilities and eligible assets. Quick asset conventions differ on prepayments and restricted cash. |
| Interest coverage | Specify the approved earnings numerator and interest measure. EBITDA needs separately supported inputs. |
| Debt-to-income | Define borrower income basis, effective frequency and which payments qualify. Individual income and business revenue have distinct meanings. |
| Gross and net margins | Use period-compatible gross profit or net income and revenue. Define zero-revenue behavior. |
| Operating cash indicators | Distinguish interval cash flow and closing balances. Define capital-expenditure treatment explicitly. |

Conventions vary by customer type, institution and context. No universal regulatory threshold is assumed. [Decision record](../adr/0019-banking-domain-contracts.md) · [Validation](../../reports/banking-domain-data-validation.md)
