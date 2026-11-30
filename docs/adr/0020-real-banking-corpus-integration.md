# Governed public banking acquisition and structured evidence

## Context

Task 401 introduced immutable synthetic banking records. SBP and bank publications have separate usage terms, reporting definitions and document lifecycles. Statutory and prudential documents may be amended at provision level. The existing catalog already governs immutable document versions and original bytes. [Data governance](../architecture/04-data-governance.md) · [Banking domain](../architecture/20-banking-domain-foundation.md)

## Decision

Use a metadata-only inventory with the existing source and document version types. Keep source rights and an operator's exact-version acquisition approval distinct from redistribution. Store approved captures under the existing private content-addressed storage boundary and retain an immutable receipt. Use the existing PDF admission, durable queue and quality eligibility. Record amendment relationships independently of document lifecycle.

For structured evidence, read bounded UTF-8 CSV and a bounded OOXML worksheet subset directly. Bind the value, official label, period, unit and qualifications to their original coordinates using a reviewed mapping. Recheck bytes and the complete observation before use. Technical tolerances and source schema assumptions are explicit.

## Alternatives

Converting workbooks to PDFs would discard worksheet identity, stored numeric literals and cell coordinates. A general-purpose spreadsheet dependency would expand parser behavior for the small supported subset. A new database schema would require a transaction, revision-selection and publication policy before a downstream workflow needs durable structured observations.

## Consequences

The parser uses the standard library. Capture receipts and reviewed observations remain private local evidence. Existing PDF and retrieval tables serve the PDF path. Real extraction, reference scoring and retrievability measurements depend on operator-approved originals. [Pipeline](../architecture/21-real-banking-data-pipeline.md) · [Acquisition runbook](../runbooks/sbp-data-acquisition.md)
