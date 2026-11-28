
# Internal retrieval services

Task 303 adds independently callable lexical and semantic search. The service takes text, a trusted scope and a typed retrieval configuration. It returns ordered parent evidence with deterministic score and provenance fields. [Architecture decision](../adr/0013-lexical-and-semantic-retrieval.md)

```mermaid
flowchart LR
    C["Trusted caller with explicit scope"] --> P["Recheck catalog and sealed extraction"]
    Q["Bounded query text"] --> L["PostgreSQL lexical atoms"]
    Q --> E["Verified offline E5"]
    P --> F["Exact eligible generations"]
    F --> T["Scoped native lexical rank"]
    F --> V["Scoped exact cosine parent rank"]
    L --> T
    E --> V
    T --> R["Verify authoritative parent and source"]
    V --> R
    R --> O["Typed ranked evidence"]
```

## Selection boundary

`TrustedRetrievalScope` carries explicitly permitted Public and Internal classifications, bounded version/run selections, any confirmed review, and the selected generation for the chosen method. The trusted caller resolves resource authorization independently. Absent or invalid scope fails closed. An explicitly empty authorized selection returns no eligible evidence. A requested version, run or generation has no authority by itself.

`ScopeResolver` reads the catalog and extraction history and uses Task 301 preparation and Task 207 review rules. Current requests use active versions without an immediate successor. Historical selection checks the known inclusive start and the known exclusive end or explicitly open interval. A known applicable successor rules out its predecessor. An explicit publication cutoff requires a known publication date at or before that cutoff. Dates in the evidence retain their original states. The effective-date selection is independent of a publication cutoff so the frozen corpus retains its declared evaluation semantics. Failed and unreviewed partial or flagged evidence is excluded. Reviewed extraction limitations remain attached. The model and lexical projection use the selected run's eligible chunks and withhold uncertain tables.

The ranking statement rechecks stored version, run, permitted access and lifecycle, including a successor created during earlier request preparation. Eligible generations are identified before taking the top results. Requested IDs with missing or incompatible index metadata fail safely for otherwise eligible evidence. An indexed historical snapshot can be rebuilt using its original indexing date, while the request date continues to determine eligibility.

## Lexical publication and queries

The index constructs independently attributable projections for title, section, original text spans, structured table serialization, source labels and contextual prefixes. The generation fingerprint binds the exact version/run and chunk set with a lexical profile. Each entry records parent ID, order, field fingerprint and weighted `tsvector`. Original plaintext remains in the sealed extraction. The lexical projection itself contains potentially sensitive derived terms, including position information, and inherits its source's access controls.

The migration creates a GIN index. Every parent row and the generation seal commit together. Concurrent identical publication converges on one generation. Replay checks the complete header, ordered parents, source-field fingerprints and derived search vectors. Conflicts fail; a different chunk set or lexical profile keeps a separate generation. Read-time checks verify the ranked parent and source-field fingerprint. [PostgreSQL GIN](https://www.postgresql.org/docs/17/textsearch-indexes.html)

Queries use a maximum of 2,048 code points and 48 lexical atoms or exact tokens. NFKC and case folding apply to the search representation. Original evidence remains untouched. Unquoted words use `plainto_tsquery`, and paired double quotes use `phraseto_tsquery`. The service ORs the resulting atoms so verbose questions can match evidence words. Mixed queries allow independent term and phrase matches. Punctuation receives no search-language authority. The system supplies all SQL operators and binds query values.

Recognized circular-style identifiers and signed numeric values get separate derived exact tokens. Normalization preserves decimal points, signs, currency and percentages, and removes grouping commas and spacing. Accounting parentheses map to a negative amount. A standalone recognized identifier or value uses the exact channel. A mixed question may also match broader lexical atoms. English can drop stop words and stem terms. The simple dictionary retains more surface forms. English stop-word-only input has a separate diagnostic. Quoted phrase matching and very long lexical terms have PostgreSQL parser limits. [PostgreSQL query and ranking controls](https://www.postgresql.org/docs/17/textsearch-controls.html)

Native rank uses `ts_rank_cd` with normalization flag 32. The uniform profile gives all channels weight 1. The field profile uses D/C/B/A weights 0.10/0.55/0.80/1.00 for source/context, body, table, and title/section/exact respectively. Lexical scores sort descending, with stable parent ID ties. Scores describe native cover density.

## Semantic ranking and reconstruction

The explicit offline provider encodes E5 queries with the published prefix and actual tokenizer. Input length is checked before inference. Selected generations must match the model and inference fingerprint. Exact pgvector cosine distance sorts ascending. A PostgreSQL window retains the closest eligible segment per parent before top-K, so repeated segments cannot crowd out distinct authoritative parents. The winning segment ID survives on the result.

Reconstruction checks the chunk-set and extraction digests and verifies the stored descriptor against the model-input mapping. Original text contains exact offsets and physical pages, with method, section and quality provenance. Table results carry the full eligible original row matrix and notes, alongside the parent rows or notes and original table source region. Context and model-only prefixes belong to the index and input representation. Failures use stable issue codes; the ranking contract keeps lexical relevance and cosine distance separate from answerability.

## Operations and handoff

The benchmark runs both engines and real model inference against disposable PostgreSQL. Production authentication, user-facing retrieval and final abstention policy remain scheduled. The caller enforces its resource decisions both when selecting generations and when handing evidence downstream. Internal text, lexical projections and vectors stay inside the trusted environment.

Task 304 can use the `RankedResults` contracts and their canonical parent identities, provenance, and method-specific scores. Keep each result linked to its generation and exact scope. Task 307 should freeze separate held-out judgments before comparing pipeline choices. [Retrieval evaluation](../../reports/retrieval-baseline-evaluation.md)
