# Data governance

BankIntel AI admits only synthetic or suitable public data. Importing real confidential customer information is prohibited, including records obtained through employment, client engagements, internal systems or production exports. Masking real customer records does not make them an allowed input. The policy applies to the repository, fixtures, prompts, caches, logs, model providers, screenshots, exports and generated artifacts.

| Classification | Scope | Handling |
| --- | --- | --- |
| Public | Reviewed materials intentionally published by an originating authority or institution | Record provenance and terms. Redistribute only when permitted. |
| Internal | Project engineering notes and synthetic internal policies, customer, loan and transaction records | Restrict as appropriate for demonstrations. Clearly label synthetic material and its generation method. |
| Confidential | Nonpublic bank materials, customer information and business records | Exclude from project intake and workflows. Quarantine accidental intake, restrict access and arrange prompt removal. |
| Restricted | Credentials, authentication material, regulated identifiers and especially sensitive records | Exclude from content intake. Use environment injection or an approved secret manager for operational credentials and restrict access separately. |

## Candidate sources and provenance

Use official regulator publication indexes for circulars, rules and guidance. Candidate publishers include the State Bank of Pakistan, applicable national regulators, and the Basel Committee for supervisory publications. Consider banks' investor-relations sites and official exchange filings for published annual reports and financial statements. Check each item for suitability, embedded personal information, use terms and governing jurisdiction. No source has been approved for redistribution in this task. Generate example policies, customer records, loan records and transactions from invented inputs with documented versioned generation rules and no private seed data.

For every accepted version, record issuer, title, document type, jurisdiction, canonical source or synthetic generator/version, retrieval time, checksum, publication date, effective interval, supersession link, classification, access rules and reuse decision. Preserve the exact source version and page, section or table position in citations. Model-generated summaries and embeddings inherit the source classification and access policy. Review changes to a publisher's terms before redistributing material and prefer a link or permitted excerpt when copying is restricted.

## Retention and access

Before intake, set a retention owner, purpose, expiry and deletion method. Keep only versions needed for permitted demonstrations, traceability or reproducible evaluation. Mark superseded versions and default to the applicable effective date. Revocations and deletions take effect at retrieval immediately. Purge applicable versions and derivatives from stores, indexes, caches and evaluation copies, and track backup expiry or deletion under the approved schedule. Keep only access-controlled audit metadata necessary to show the deletion outcome.

Enforce permissions server-side for intake, search, citations, export, deletion and operator access. Minimize output and telemetry. Mask identifiers in synthetic demonstrations where realistic raw values add no value. Review uncertain classifications before accepting material. If disallowed data enters a workflow, suspend access and propagation, remove affected copies under owner review, and rotate exposed credentials when appropriate. Runtime enforcement and automated lifecycle controls are planned.

## Persisted portfolio evidence

Task 204 stores SHA-256-addressed original bytes in a private local root and preserves source, version, access, rights and extraction history in PostgreSQL. Byte sharing retains distinct logical records and permissions. Apply the same classification to stored originals, OCR observations, page text and tables. Retrieval, administration and redistribution remain trusted internal responsibilities. An explicit trusted, version-bound rights approval is required for redistribution eligibility. The catalog never publishes files. Retention decisions must coordinate metadata, derived results, backups and artifact references. See the [storage and reconciliation policy](08-document-persistence.md).

For Task 206, record the local evaluation permission source separately from the redistribution decision. Store only metadata and aggregate results in Git. Keep originals, renders, extracted text and reference annotations under private access and retention controls. Use a fresh disposable database and a separate artifact root. Exclude proposed documents while use permission or source access is ambiguous. See the [corpus screen](../../reports/real-world-document-evaluation.md).
