
# ADR 0011 — Quality-aware document chunking

Status: Accepted for the Task 301 internal preparation boundary.

## Context

An accepted document version and a successful ingestion job can have several sealed extraction runs. A run can contain partial text, OCR conflicts, and uncertain financial layout. Future consumers need reproducible, budgeted inputs with citable source coordinates and the same access, date, and review caveats as the original evidence.

## Decision

Build chunks from a caller-selected accepted version and exact sealed run. Apply the Task 207 quality policy and the catalog's declared successor facts. The trusted caller resolves resource authorization and supplies the permitted classifications and any verified review. Derived evidence inherits the source classification. Keep publication, effective dates, lifecycle, provenance, and the manifest's redistribution review distinct.

Use immutable contracts and a domain-separated SHA-256 hash of canonical JSON. Each chunk carries exact original spans or table components plus a separately rendered input. Treat unsupported table structures as explicit ledger entries and retain their originals in extraction history. Use block order and section paths for the primary strategy. Fixed and recursive text windows are comparative baselines. They share the same eligibility, table handling, and source validation.

Use a provisional four-code-point estimate with a small counter interface. Account for generated context in the budget. Record an explicit budget exception for a whole table row or note that cannot fit. Preserve oversized text with bounded splitting. Document the model-specific retokenization and acceptance work in the handoff. [Evidence preparation and chunking](../architecture/11-evidence-preparation-and-chunking.md)

## Alternatives and consequences

- Off-the-shelf text-only splitting would reduce implementation effort. It would require additional machinery to preserve exact source offsets, table coordinates and extraction quality, so this task builds directly on the existing extraction blocks.
- Model tokenization would give more accurate budgets for a known model. The provisional counter keeps this pass offline and model-independent. A later adapter supplies the actual tokenizer and its configuration identity.
- Durable publication would make sense once a consumer requires a shared, persistent selection. Task 301 deterministically rebuilds from sealed inputs and validates a complete chunk set before returning it. Durable publication is designed below and deferred. The existing PostgreSQL migration chain remains the operational schema.

## PostgreSQL publication design

When durable publication is needed, use a chunk-set table with the set ID, schema, version/run foreign key, strategy and configuration digest, evidence digest, and the immutable scope and exclusion ledger. Use a chunk table keyed by set ID and sequence with a unique chunk ID within the set. Enforce membership in the exact version and run via a composite run reference. Keep access classification alongside the version-bound scope, irrespective of shared bytes. Store ordered offsets, table rows and rendering payloads in JSONB with relational ordering and identity fields. Preserve a distinct selection record only if a later workflow requires it.

Build and validate the entire set before opening a write transaction. Serialize insertion on a unique canonical input key covering version, run, scope, schema and configuration. Insert all rows, verify the expected ordered child count and digest, and seal the set in the same transaction. Readers expose sealed sets. A concurrent exact replay compares the canonical payload and returns the sealed set. Different results for one canonical input are conflicts. A changed run or configuration creates another set. Publication leaves existing selection untouched and preserves both the sealed extraction and historic chunk sets.
