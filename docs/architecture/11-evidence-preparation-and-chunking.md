
# Evidence preparation and chunking

Task 301 turns one explicitly selected extraction run into an immutable internal chunk set. It operates on accepted catalog metadata and ordered extraction blocks. Lexical and semantic retrieval are later phases. [Architecture decision](../adr/0011-quality-aware-document-chunking.md)

```mermaid
flowchart LR
    C["Trusted caller and exact selection"] --> E["Evidence preparation"]
    V["Accepted version and declared successors"] --> E
    R["Sealed extraction run"] --> E
    E --> Q{"Access scope and evidence eligibility"}
    Q -->|"Reject"| X["Typed reason"]
    Q -->|"Allow"| S["Fixed, recursive or structure-aware splitting"]
    S --> P["Exact source fragments and separate retrieval text"]
    P --> K["Validated immutable chunk set"]
```

## Selected evidence

`EvidencePreparation.prepare` resolves the requested version using `DocumentCatalog.get_version` and the requested UUID using `ExtractionHistory.get_run`. The trusted caller supplies the allowed classifications and any human review confirmation. Empty or incompatible scope fails closed. A run for another version, failed run, withdrawn version, or unreviewed partial or flagged evidence is rejected. Catalog successor facts prevent using a predecessor as current once an immediate successor is registered. An explicit historical date uses known inclusive starts and known exclusive ends, with a declared inapplicable end treated as open. A successor with a known start on or before that date blocks its predecessor. Unknown dates remain unknown. A current active version may have unknown dates. Historical selections require supported date bounds.

Reviewed partial evidence keeps its partial state, warnings, flags and review requirement. Native/OCR conflicts remain visible. The Phase 2 policy decides which structured tables can be exposed. An ineligible table has a ledger entry pointing to its original run and block. Any safe text already present in other extraction blocks stays available with its review flags. The source manifest's access, publication, effective dates, provenance, artifact digest and redistribution review accompany each chunk. A caller resolving export permission uses the separate catalog rights decision. Future consumers also enforce resource access, revocation and retention at their own read boundaries. [Phase 2 selection and provenance](10-document-intelligence-overview.md) · [Data governance](04-data-governance.md)

## Source and rendering contracts

A text fragment stores one exact string slice and its half-open, zero-based Unicode code-point offsets in the original block text. Each reference carries a zero-based ordinal in the selected run, a one-based physical page, the source region when available, the block's section path and type, native/OCR/manual method, confidence and block/page flags. A block's region describes the original block. The chunker has no finer geometry for a slice or a cell. Multi-block text preserves each individual reference. Page assessment raw text and parallel OCR observations remain addressable in the sealed run. The coverage universe consists of ordered result blocks.

`context_prefix` stores generated heading or repeated header context. `retrieval_text` renders it together with the source fragments. Two newlines between text blocks are generated format separators. The original strings remain separate and are unchanged. Running headers and footers are kept with their extraction flags. A stable section label is inherited from the actual block path. Prepared chunks share the selected version, run, access and global review state. All strategies split adjacent groups when local block or page flags differ.

A table segment carries the source block, exact original row range and column count, original header count, original cells, and exact note indexes and strings where present. JSON row arrays in the retrieval representation retain field boundaries and make empty cells, punctuation, currency symbols, negatives and embedded line breaks unambiguous. Oversized tables chunk by contiguous whole rows. Each continuation can repeat earlier original headers as labelled context separate from its row payload. When context consumes the maximum budget it is suppressed with a notice. Notes appear with the last row group if they fit and otherwise appear in ordered note-only segments. The source table identifier is the run UUID and block ordinal. Some extractors retain a note both on the table and as a separate block. Both original references survive.

## Strategies and budget

| Strategy | Behavior |
| --- | --- |
| Fixed | Uses the largest budgeted prefix under the target and allows bounded overlap. The baseline may cross section changes. |
| Recursive | Prefers paragraph, line, sentence, then word boundaries within the window. Falls back to a bounded Unicode code-point split. The English heuristics avoid decimal punctuation without intervening whitespace and recognize a few common abbreviations. |
| Structure-aware | Groups compatible ordered blocks by section, starts a new group on headings, prefers whole-block boundaries, and can use the maximum budget to keep sections coherent. Lists, steps and standalone note text remain attributed. Overlap is confined to a split inside one source block. This strategy uses explicit document structure. |

The default target, maximum, and overlap are 384, 480, and at most 48 estimated tokens respectively. The estimate is `ceil(Unicode code points / 4)` over the complete rendered input. It can undercount dense numeric, symbolic, or multilingual material and overcount some natural-language units. A large section prefix remains in metadata when the budget would make it disproportionate. Long text uses mapped fallback splits and no content truncation. One indivisible table row or note can exceed the hard limit with a typed notice. The benchmark counts these exceptions as budget violations and reports them separately from unflagged violations.

## Identity and validation

Contracts serialize to sorted-key, compact ASCII JSON with Unicode escapes and list order preserved. SHA-256 hashes use domain namespaces and a null separator. The configuration hash includes strategy, strategy version, counter identity, target, maximum and overlap. The chunk hash covers the entire payload, including schema, scope, original span or table ranges, text, rendering and sequence. The set hash covers its canonical payload including ordered chunk IDs and bodies, an independent digest of the original extraction, and the table exclusion ledger. A different run, source scope, configuration or chunk body has a distinct identity. Replaying the same accepted inputs produces byte-identical canonical serialization.

Before returning a set, validation checks exact spans and source flags, section and block order, every original text position and trusted table row or note, the exact exclusion ledger, overlap, expected rendering, counts, exceptions, and identities. A chunk set is returned only after these checks. Rebuilding leaves the source and all other chunk identities available. PostgreSQL continues to store the existing catalog and sealed evidence. [Durable publication design](../adr/0011-quality-aware-document-chunking.md#postgresql-publication-design)

## Task 302 handoff

Use the validated ordered `ChunkSet` and its `EvidenceScope`. Bring a versioned `TokenCounter` implementation and a matching `ChunkingConfiguration.counting_method`. Rebuild and measure boundaries with the chosen model's tokenizer, including special tokens in the agreed count contract. Resolve intentionally oversized table components before supplying a model input. Keep source fragments, access, and diagnostic flags on any derivative. Use an explicitly chosen set and a separate policy for material that may leave the trusted environment.

Structural coverage, mapping and requirement preservation indicate how faithfully preparation retains evidence. Future evaluation needs independent questions, relevance labels, and authorization scenarios to measure retrieval quality. [Offline strategy comparison](../../reports/chunking-strategy-evaluation.md)
