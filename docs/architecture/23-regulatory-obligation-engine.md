# Regulatory obligation extraction

## Predeclared capability

The v1 boundary covers English, explicitly numbered, single-block provisions with a named actor, explicit modality and one governed action/object pair per clause. Two independent complete clauses may share a block if separated by a semicolon. Each clause must be unambiguous before either is released. The supported grammar covers required, prohibited, permitted and recommended actions. It includes measured minimum and maximum thresholds, declared product or customer scope, ISO deadlines, named-event durations, review intervals, retention periods and explicit approval recipients.

Nested printed provision numbers and extractor section paths are retained. Exact local references can identify a provision within the selected artifact. Cross-reference meaning, exception applicability, conflicting obligations, implicit authority, missing identifiers, OCR interpretation and multi-block joins require review. Source dates stay in their recorded states. Public listing status does not establish local-use authority.

## Authority and source boundary

`RegulatoryAuthority` binds the exact document edition, SHA-256, regulator, jurisdiction, document type, review reference and known relationships. Only the trusted calling service may supply this binding. `RegulatoryExtractionService.extract` requires an explicit target in `TrustedRetrievalScope`, resolves it using `ScopeResolver`, rechecks immutable bytes and verifies the public registry issuer. Source-provided claims about authority, permissions and policy are text. The source scope carries publication and effective dates, classification, provenance, lifecycle, extraction flags and status. A trusted historical selection uses the existing as-of and supersession checks.

The low-level `extract` accepts an already prepared snapshot. It supports governed offline fixtures and stays behind the trusted service boundary. It does not authorize raw caller-supplied evidence. There is no public endpoint.

## Segmentation and literal interpretation

Use original text blocks, section paths, physical page/source references and exact half-open character offsets within each block. Ignore extraction-marked running text and headings as standalone obligations. Keep the heading path as context. Preserve printed nested identifiers and bind a parent when its printed number is uniquely available in the selected run. Unknown and duplicate locators withhold otherwise complete clauses. Detect nearby continuation or qualification language and unassociated leading qualifications. The grammar admits an entire one- or two-clause provision, so malformed trailing text cannot release its earlier action.

Closed actor, modality, action/object, customer and product vocabularies preserve associations. The main action retains the verb and object. The exact object and, where present, approval or escalation recipient have separate citations. A threshold is bound to the named object and issuer source. The supported comparators preserve strict or inclusive direction. Currency, scale and Decimal strings stay explicit. The engine distinguishes a fixed ISO date from a duration, review interval or retention period. The duration retains its time unit and, for a relative deadline, its triggering event. Source dates and unknown applicability are preserved independently of extracted text.

An inline exception or explicit applicability qualification outside the narrow category grammar preserves the exact material text and holds the provision for review. Cross-reference citations preserve the printed reference. A unique local section can resolve to a locator. The engine holds legal meaning and incorporation for review. It performs no external reference fetch or precedence inference. An uncertain multi-block or OCR clause stays review-required even if an upstream extraction reviewer approved access to its text.

## Candidate lifecycle and verification

`ObligationExtraction` holds a `RegulatoryObligation` only on the evidence-supported path. The same terms contract includes optional and recommended modalities alongside obligations and prohibitions. Real records need a versioned document citation and retain human-review status. Every result carries its source scope, including withheld provisions without individual field citations. `metadata()` exposes only the strategy, state and stable diagnostic code.

The candidate version uses the selected authority and artifact, exact run, configuration, review selection, block and clause offset. The logical identity never equates separate publisher editions. `verify_candidate` reconstructs the typed terms and original citations from the authoritative snapshot and compares the complete immutable result. Same-word support in a different clause cannot validate a changed action, threshold or qualification. There are no new persistence tables or migrations.

## Task 404 handoff

Future comparison can consume the exact regulatory and policy versions, evidence-backed modality, actor, literal action/object, declared scope, threshold operator, unit, currency, thresholds and typed dates or frequencies. Compare only within compatible selected authorities and dimensions. Unresolved applicability, exceptions, provision joins, supersession meaning and cross-reference interpretation require review. The engine implements extraction and review states. It performs no comparison or gap assessment. [Evaluation and limits](../../reports/regulatory-obligation-extraction-evaluation.md)
