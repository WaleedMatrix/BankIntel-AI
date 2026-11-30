# Real banking data pipeline

The metadata inventory records Public publisher sources, each artifact's existing document-version identity, and independently scoped relationship evidence. Every new candidate starts pending. An operator approval binds one reviewed version to one HTTPS URL, a local-use decision, its evidence, and a retention owner and expiry. A separate decision governs embeddings. The existing version- and SHA-bound redistribution contract applies to any authorized redistribution workflow. [Source inventory](../../reports/sbp-source-inventory.json) · [Data governance](04-data-governance.md)

| Stage | Implemented boundary |
| --- | --- |
| Metadata | `public_inventory` validates publisher origin, identities, date states and relationship endpoints |
| Capture | `public_acquisition` reads one approved URL with bounded redirects, timeouts, MIME and file signatures, and stores an immutable receipt and fingerprinted original |
| PDF | `scripts.sbp_corpus pdf-case` stages an authorized, verified PDF for the existing disposable Phase 2 evaluation, with declared lifecycle |
| Structured reader | `public_tables` reads UTF-8 CSV and OOXML workbook parts with original coordinates |
| Evidence binding | `public_observations` checks a reviewed mapping against a verified receipt and the source's value and label coordinates |
| Evaluation | `score_sbp_structured` compares private output with separately authored coordinate, value state, unit and period references |

## File and source boundaries

The capture limit is 20 MiB. Intake uses one artifact per invocation, a maximum of three same-origin redirects, ten-second socket operations and a 40-second streamed-byte deadline checked between reads. A publisher digest, when available and recorded by the operator, must match. A locally computed SHA-256 pins the original capture for exact replay. Same bytes share a storage object while different publisher/version identities keep separate receipts. A duplicate identity with a conflicting pin or receipt raises an error. The operator controls rate and schedules capture requests serially. Circulars with only an HTML index and EasyData series without a verified export URL remain metadata-only.

CSV requires UTF-8 and preserves one-based physical line and field coordinates. Multiline rows require an explicit future reader extension. OOXML uses one-based worksheet coordinates and a named worksheet. Limits include 128 archive members, 32 MiB declared expanded length, 8 MiB per XML part, 20,000 rows, 256 columns, 120,000 cells and 8,192 characters per cell. The five-second parser deadline is checked at loop boundaries. DTDs, external relationships, embedded objects and macros are rejected. Formula and error values require review. The original workbook remains available for authorized checks of formatting, formulas and cached values. Legacy XLS, localized separators, formatted Excel date serials and unlabeled unit/period layouts require review.

## Financial semantics

A reviewed mapping pins original series, unit, period and qualification labels and coordinates. It supplies explicit institution or sector population, stock, flow or published indicator role, reporting basis, revision state and dates. An observation records the original decoded cell and the immutable artifact receipt. A present zero, missing cell, explicit suppression marker and review-required value remain distinct. Monetary values use Task 401 amounts with explicit thousand, million and billion scale. Percentages retain percentage points, ratios remain dimensionless, and rates preserve an explicit currency pair and up to twelve decimal places. Supported amount, percentage and ratio values retain at most six fractional places. Ambiguous, unsupported or over-precision values remain visible for review. Worksheet numeric input represents the stored OOXML decimal literal, subject to the publisher application's original numeric precision. The pipeline applies no FX conversions or annualization.

Institution observations retain consolidated or standalone basis and audit state. Sector and economy observations stay separate from synthetic borrowers. The observer treats financial definitions and stock or flow semantics as reviewed metadata. Accounting reconciliation awaits verified comparable institution records. PDF page and table-cell citations keep their existing Phase 3 contract. [Phase 3 release boundary](19-phase-03-capability-boundary.md)

## Publication and persistence

The adapter writes private local observations keyed by source version. Exact replay uses the original byte digest, same approved scope, sheet and mapping. The structured verifier reconstructs the complete set of observations. Durable structured snapshot publication remains a later decision. The existing PDF schema remains at `0005_lexical_retrieval`. [Decision record](../adr/0020-real-banking-corpus-integration.md)
