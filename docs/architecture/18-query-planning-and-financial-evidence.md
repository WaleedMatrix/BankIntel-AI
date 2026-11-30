# Query planning and financial evidence

`GroundedGeneration` derives a `QueryPlan` from the original question. `TrustedRetrievalScope` arrives through the existing internal boundary and independently governs allowed access, document versions, extraction runs and effective dates. The planner has no authorization fields. The immutable plan contains the original request, schema version, intent, entity/field pairs, optional document key, historical date, reporting period, table requirement, planning method and typed issue. Strict Pydantic validation rejects surplus fields, unknown intent, duplicate or unsupported requested fields and contradictory date and period constraints.

## Request interpretation

The planner accepts the established literal grammar, a bounded collection of direct, inverted and possessive questions, named explicit rows, policy-owner and effective-date forms, and selected review and quarter vocabulary. It accepts up to four requested records. Request field aliases come from a checked-in vocabulary. It never infers that a minimum is a maximum or that a percentage implies a monetary value. Unsupported qualifiers remain in the original request and cause a safe unsupported result. The language does not infer abbreviations or resolve arbitrary circular IDs through fuzzy text matching.

The service ranks the unchanged query using E5 exact cosine. A document key filters the already-authorized returned parents. It can fail with no matching support when an authorized document is outside the candidate depth. A historical date must equal the trusted caller's already selected date. A period constraint requires an exact original reporting-period value in the relevant table row. A table row request never falls back to a text paragraph.

## Exact financial evidence

In an eligible reconstructed table, the row selector is an exact case-insensitive row label, and the column selector uses an exact canonical label or one of the reviewed aliases. Declared single headers are used when they have a recognized first-column role. Native tables with no declared header use the original first row only when it identifies the Policy or Control column and all remaining labels match the closed vocabulary or known auxiliary columns. A table blocks only slots for which it actually has a relevant row and column. Ambiguity in an unrelated table column no longer prevents a supported text answer.

Financial cells carry the retrieved parent and source table, original row and column indexes, header path, untouched cell text, reporting-period value, applicable footnotes and interpreted currency or percentage when recognized. Interpretation preserves sign and uses Decimal with no currency conversion, ratio derivation or comparisons. Dollar symbols are retained as symbols. They carry no inferred ISO currency. Source table identity remains the original extraction run, physical page and block index.

Repeated row keys, repeated canonical columns, multiple header tiers, uncertain source flags and applicable footnotes or inline notes prevent a release through this path. An empty requested cell yields missing support. A negative balance is unsupported under the current minimum-balance interpretation. An adjustment preserves original parentheses or an explicit minus sign. A comparison-direction cell can return a supported exact phrase, while comparisons against user-supplied numbers and inclusive/exclusive deductions remain unsupported.

## Packing and verification

Each field resolves separately across scoped parents. Conflicting values or missing required fields prevent a complete answer. Model context retains server-owned source IDs and original text or source-mapped rows under the existing tokenizer budget. Release still requires exact value and quotation checks, all requested fields and verification of the corresponding authoritative evidence. Diagnostic metadata records planning time without including raw planner output. The application has no model-assisted planning stage.

See the [architecture decision](../adr/0018-query-understanding-and-evidence-resolution.md) and [evaluation](../../reports/query-understanding-and-financial-evidence-evaluation.md).
