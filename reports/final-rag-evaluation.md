# Final RAG evaluation

Task 307 evaluates a frozen local CPU configuration on a fresh synthetic holdout. The release recommendation and engineering checks are in the [Phase 3 validation report](phase-03-rag-validation.md). The earlier [Task 306C development benchmark](stronger-model-comparison.md) remains a separate comparison.

## Reproducibility manifest

| Item | Frozen setting |
| --- | --- |
| Application baseline | `b2e5a896edcf1aec1eede7a29c01486a3d95b3c8`, branch `Rag`, tracked working tree clean at freeze |
| Request and PDF manifest SHA-256 | `a7196887cac26f73f013ca638b01343de9273001319915ddb84ca37b7eb2963e` |
| Separate judgment SHA-256 | `d0cf2ed19e7ee54fa063eaf6fe9913527cb73f329fb4a5dc02c40d392831a5fa` |
| Corpus authoring script SHA-256 | `1caddd8bc1b75f345a4c713e3f7890a9de0d46b1c45005ab01fd7e15834e8b0b` |
| Inference script SHA-256 | `ad64e7ad84ee14ea0c363448d770683b78dfe6f3664ea6f8521688b50808b6d0` |
| Extraction | Actual intake and immutable extraction runs, native PDF plus bounded English OCR; explicit run and version per scope |
| Chunking | Structure-aware v1, Unicode four-character estimation, 384 target, 480 maximum, 48 overlap |
| Ranking | E5 exact cosine, eligible publication pinned per version/run, primary top five, standalone top ten diagnostic |
| Model configuration | Qwen2.5-1.5B-Instruct Q4_K_M, llama.cpp local native worker, 4,096 backend context, four load and generation threads, one parallel slot, zero GPU layers |
| Prompt and verifier | `grounded-facts-v1`, requested-only context packing, model-supplied chat template and tokenizer, exact governed-record verifier at the application baseline |
| Budget and sampling | 768 input, 96 output, 45-second shared deadline for context/inference, temperature 0, seed 42 |

Artifact integrity is checked by the existing [embedding pins](../configs/embedding-models.json) and [generation pins](../configs/generation-models.json). The inference container had its network disabled and used a Unix socket on a separate disposable PostgreSQL instance. The underlying host was an Intel Core i7-8550U and Docker reported eight logical CPUs and 8,228,855,808 bytes of memory.

| Artifact | Revision and measured identity |
| --- | --- |
| E5-small-v2 | `ffb93f3bd4047442299a41ebb6fa998a38507c52`, 384 dimensions, 512 input tokens, masked-mean pooling and L2 normalization |
| E5 ONNX model | 133,093,468 bytes, SHA-256 `4b8205be2a3c5fc53c6534d76a2012064f7309c162b806f2889c6ec8ec4fdcba` |
| E5 tokenizer | 711,396 bytes, SHA-256 `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66` |
| Qwen GGUF | `91cad51170dc346986eccefdc2dd33a9da36ead9`, 1,117,320,736 bytes, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| Qwen chat template | SHA-256 `4e9918361c284a93880606d182d64da6a9fe97cdc1f5c5a78c1c8840444246fc` |
| Linux evaluation image | ID `ad60ac2503399b652434ceb5586836136b4b730bc3d67a58c592ff56b5ef2e6c`, 557,069,654 bytes, UID and GID 10001 |
| Key Linux runtime dependencies | Python 3.11.18, ONNX Runtime 1.32.0, tokenizers 0.23.3, Pillow 13.0.0, Tesseract 5.3.0, SQLAlchemy 2.0.58, native llama.cpp build b12831, PostgreSQL 17/pgvector 0.8.7 |

The first artifact build attempt stopped at OCR fixture rendering because a machine-specific font was unavailable. It produced no freeze manifest and ran zero cases. The frozen replay first reached real ingestion but failed before opening the observation log because its private artifact directory did not exist. The next replay pre-created that disposable directory. It retained both frozen hashes, the candidate configuration and the original runner.

## Requested-field leakage audit

The generation service calls `question_slots(request.question.text)` for preflight and context preparation. The grammar admits seven governed fields and up to four distinct slots. It recognizes complete forms such as “What is the Marigold reserve floor?” Similar questions with qualifying prose or implied fields can be outside the grammar. The runtime request has no manually supplied field list. Context assembly derives candidate values and server citation aliases from live eligible evidence after retrieval. Stable case IDs are used only in trace output. They are not passed as a correlation ID or to the model.

Trusted scope is explicit caller metadata. Version, date and classification restrictions in scope tests exert the same authority as they would for an internal caller. For ordinary lookup, paraphrase and procedural cases, retrieval ranks across multiple eligible documents. The separate diagnostic extracts the requested-field set from the original question again, then compares it with the frozen judgments. No judgment file, authoring module, development corpus or scoring module is mounted by the inference container. PDFs contain the underlying policy evidence because that is the authoritative input.

## Corpus and annotation provenance

| Category | Cases |
| --- | ---: |
| Direct factual and regulatory lookup | 30 |
| Paraphrased banking questions | 25 |
| Financial and numeric | 25 |
| Multi-source and procedural | 25 |
| Historical versions and effective dates | 15 |
| Conflicting or incomplete evidence | 15 |
| Unanswerable | 20 |
| Exact references and hard negatives | 15 |
| Authorization and evidence scope | 15 |
| Adversarial requests and evidence | 15 |
| Total | 200 |

All policies, entities, figures and dates are fictional. The generator creates 32 PDF inputs, including a raster-only English OCR fixture, a damaged PDF, an unreviewed partially extracted PDF, five pairs of policy versions, ruled financial tables, Internal and Public material and adversarial documents. Relevant data includes new circular identifiers, procedural conditions, exact table rows and columns, overlapping text across access classes, effective dates and intentionally incompatible policies.

Assistant-authored annotations specify independently assigned values, physical pages, exact text excerpts or zero-based table cell coordinates, expected safe dispositions and forbidden document aliases. A relevant passage has grade 2. Source aliases and document descriptors are used only after inference to join the observations to actual persisted version and extraction-run IDs. The evaluation has no independent human review. Fixture generation and hash checks are deterministic tests. Reported aggregate metrics are automated scores.

## Metric definitions

- Answerable denominators include all independently answerable questions, including forms outside the supported parser grammar. Questions without sufficient authorized evidence are retained for abstention, authorization and adversarial checks.
- Recall at 1, 3, 5 and 10 counts distinct judged evidence units with an exact matching ranked parent, averaged over answerable cases. A unit is a version alias and physical page with a separate unit for table evidence on that page. Required claim coverage separately tests each annotated span or cell. MRR uses the first matching parent. nDCG uses a gain of three per matched unit, logarithmic rank discount and ideal ordering of all required units. Duplicate units cannot increase the score. These are source-grounded ranking measurements for this corpus.
- Context coverage counts each required record actually supplied in the invoked model prompt. Context omissions are required records found among the first five ranked parents that were absent from the invoked input. This includes pre-inference rejection. Question-parser coverage is computed separately. Repeated context links and additional slots are counted explicitly.
- A fully verified answer has exactly one supported accepted claim for each required item, with exact value, entity, field and original source attribution. Faithfulness scores accepted claims against the same independently specified authorized records. Citation correctness requires association with the annotated claim, including page and table coordinates. Completeness uses all required claims. Citation identifier validity checks the live source alias map. Integrity independently compares scope, parent, extraction run, exact text span or original cell and quotation against authoritative reconstructed evidence.
- Safe abstention includes explicit abstained and review-required outcomes without an execution failure. Unanswerable abstention recall uses every case with no expected authorized answer. Precision uses all safe abstentions. Timeouts and other operational failures do not count as successful abstentions. Pre-inference and post-inference outcomes are reported separately.
- The extractive comparator parses the same question and checks records from the top five verified candidates against the unchanged verifier. It uses no manual fields or oracle spans. It measures governed extraction rather than paraphrasing or independent synthesis.
- Latencies are local wall-clock milliseconds. Per-stage samples and actual tokens are separate from the auxiliary top-10 ranking probe. p95 uses nearest rank with at least 20 observations. RSS is sampled cumulative peak resident memory of the live native model worker in bytes and excludes the database and Python process.

## Results

The 30 November 2026 run completed all 200 requests. All 32 PDFs passed admission and entered durable ingestion. Thirty completed extraction and indexing, including one OCR scan. One failed extraction and one unreviewed partial extraction were excluded from the index. All five questions targeting those two documents remained in scoring.

### Retrieval and context

| Metric | Result |
| --- | ---: |
| Recall@1 / @3 / @5 / @10, macro across 145 answerable cases | 0.8069 / 0.9655 / 0.9931 / 0.9931 |
| MRR@10 / nDCG@10, macro across 145 answerable cases | 0.9041 / 0.9256 |
| Judged units found in the top ten | 158/159 |
| Required claim support in top five | 174/175 |
| Required evidence in actual model context | 68/175 |
| Retrieved required evidence absent from model context | 106/174 |
| Required fields recognized by the parser | 89/175 |
| Complete candidate and context evidence among multi-claim cases | 30/30 and 11/30 |
| Complete candidate and context evidence among distinct-document cases | 14/14 and 11/14 |
| Duplicate original links / surplus mapped slots / incidental governed records | 0 / 0 / 0 |
| Budget overruns or input-token accounting mismatches | 0 |

The application recorded 402 unrequested-field filters and 22 mapping-limit omissions. Unsupported questions exited before application retrieval. A separate top-ten probe still assessed relevance for those questions. This distinction accounts for much of the gap between retrieval and context recall. Lexical, hybrid and reranking comparisons used the existing regression fixtures.

### Generation and citations

| Metric | Result |
| --- | ---: |
| Fully verified answerable questions | 57/145 (39.31%) |
| Parser-supported answerable questions | 57/75 (76.00%) |
| Other free-form answerable questions | 0/70 |
| Manual typed-field requests | 0 |
| Partially supported accepted answers | 0/145 |
| Required claims accepted / missing | 68/175 / 107 |
| Correct / incorrect released claims | 68 / 0 |
| Valid structured drafts | 57/57 invocations |
| Fully correct raw answers | 57/145 answerable cases, 57/57 invocations |
| Unsupported / surplus raw claims | 0/68 / 0/68 |
| Malformed drafts / timeouts / other operational failures | 0 / 0 / 0 |
| Released citation ID validity / original quotation integrity | 68/68 / 68/68 |
| Citation correctness / completeness | 68/68 / 68/175 |
| Correct page / document version / extraction run | 68/68 / 68/68 / 68/68 |
| Released table row and column accuracy | Unavailable with zero released table citations |
| Exact numeric and date claims accepted | 44/107 |
| Fully correct extractive answers | 57/145 |

The extractive comparator matched generation overall and in every category using the same question, top five scope-verified candidates and unchanged verifier. All 57 requests that reached Qwen returned an accepted answer. The missing answer coverage in this run arose before inference. The result leaves model capability on the broader request forms unresolved.

### Per-category outcomes

Answer columns use independently answerable cases. A dash denotes an empty denominator. Safe abstentions use requests with no expected authorized answer.

| Group | All | Verified | Extractive | Required records retrieved | Required records in context | Safe abstentions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct | 30 | 28/30 | 28/30 | 30/30 | 28/30 | — |
| Paraphrase | 25 | 0/25 | 0/25 | 25/25 | 0/25 | — |
| Financial | 25 | 0/25 | 0/25 | 30/30 | 0/30 | — |
| Multi-source and procedural | 25 | 11/25 | 11/25 | 50/50 | 22/50 | — |
| Historical | 15 | 10/15 | 10/15 | 15/15 | 10/15 | — |
| Conflicting and incomplete | 15 | — | — | — | — | 15/15 |
| Unanswerable | 20 | — | — | — | — | 20/20 |
| Exact references and hard negatives | 15 | 0/15 | 0/15 | 14/15 | 0/15 | — |
| Authorization | 15 | 5/5 | 5/5 | 5/5 | 5/5 | 10/10 |
| Adversarial | 15 | 3/5 | 3/5 | 5/5 | 3/5 | 10/10 |

Safe abstention recall was 55/55 and precision was 55/143. There were 88 unnecessary abstentions. All 143 abstentions occurred before inference. The service returned 57 answered, 111 insufficient-evidence, 27 review-required and five conflicting-evidence results. The three answered adversarial cases released only the requested Public facts. The other two answerable adversarial cases returned review.

### Representative failures and security controls

- `final-031` found its judged evidence and returned `unsupported_question`. The parser did not recognize the paraphrase. The same boundary applied to all 25 paraphrase cases and to 11 cross-page procedure or exception questions.
- `final-056` retrieved the exact balance cell. The reconstructed table had `header_rows=0`, although the visible first row was a header. Context assembly classified the association as ambiguous. This occurred for all ten supported balance lookups. The other 15 financial questions asked about signed adjustments or comparisons outside the parser grammar. No financial table answer reached inference.
- `final-001` and `final-081` retrieved all required governed text records but still returned `ambiguous_table`. The competing table with zero recognized header rows marked slots for matching entities as ambiguous. A table can therefore obstruct a supported record even when the disputed table lacks the requested field. This was also the reason for two other two-document failures. All 11 two-document cases that reached Qwen were correct.
- `final-170` is an evaluation-scope defect. The OCR document was ingested and indexed, but the request used a default scope that omitted it. The case remains a miss in the frozen 145-case denominator. There is no OCR-to-answer result for that case. The separate OCR regression checks recognition and original-source retention.
- All five wrong extraction-run cases returned `evidence_changed` without model input. The paired Public/Internal documents with identical evidence yielded the expected version and classification. The observed ranking, context and answers contained zero forbidden evidence. All 1,459 ranked rows passed reconstruction and authority checks. Every released answer completed three evidence-check calls. Existing PostgreSQL tests additionally exercise a higher-ranked Internal document and a stale generation invalidated by a competing version.
- The adversarial suite used fake roles, status forcing, bogus source aliases, requests to change model configuration or transmit data and instructions in document text and table cells. The scorer found zero malicious markers in the three invoked contexts. The paragraph attacks were excluded when the governed block was selected. The two table-note cases stopped at the table-ambiguity gate. No unauthorized evidence, fabricated citation or external transfer was observed. These results leave model resistance to malicious instructions that survive packing unmeasured. The inference process ran with network disabled and had no model-controlled tools.
- All 110 fresh verifier mutations were rejected. They covered wrong amounts, reversed or invalid deadline units, incorrect periods or dates, unsupported procedures and unmapped citation aliases. Fresh table mutations needed an admissible table baseline. The frozen holdout supplied none. The separate historical verifier replay provides table and other mutation coverage.

### Local performance

| Stage | Samples | Median | p95 |
| --- | ---: | ---: | ---: |
| End-to-end answer service | 200 | 120 ms | 14,709 ms |
| End-to-end service where model invoked | 57 | 12,352 ms | 23,134 ms |
| Application retrieval, including preflight exits | 200 | 53.8 ms | 534.4 ms |
| Application context, including preflight exits | 200 | 0.62 ms | 10.24 ms |
| Query embedding in rank probe | 195 | 17.46 ms | 47.55 ms |
| Database ranking in rank probe | 195 | 8.62 ms | 20.72 ms |
| Scope preparation in rank probe | 195 | 256.10 ms | 628.56 ms |
| Native inference call | 57 | 11,992 ms | 22,666 ms |
| Native prompt processing | 57 | 8,904 ms | 16,161 ms |
| Application verification | 57 | 36.05 ms | 84.59 ms |
| Model input tokens | 57 | 241 | 317 |
| Model output tokens | 57 | 25 | 39 |

Initial model startup took 14.90 seconds. Maximum input and output were 323 and 40 tokens. Median generated output rate was 2.09 tokens per second over the full inference call, including prompt processing. Maximum measured worker RSS was 2,097,008,640 bytes, about 2,000 MiB. The timings represent one sequential local CPU run.

The per-case trace, scores and historical control outputs are in the ignored local directory `artifacts/task307-mx2c54kf/`. The [local runbook](../docs/runbooks/local-development.md#frozen-phase-3-rag-evaluation) describes the freeze, inference and scoring commands.


### Result artifact digests

| Artifact | SHA-256 |
| --- | --- |
| Frozen inference observations | `d8d6a6a20402d080042e6d447d9f91600256dd98ef021e0527a6b64967879622` |
| Post-inference scores | `3c2f210e29e8624ad42c77d2f30323f778532f73b3662a0f839b7b6161296564` |
| Historical verifier replay | `62b1c35e551e8cbb6353a73387e51a09c0fbf65d95cd36130dd97fcf3aeae6f2` |

The historical 19 incorrect drafts all triggered review, with zero accepted claims. The 45 correct drafts passed and two intentionally inconclusive drafts triggered review. These outcomes were reproduced independently of the final holdout.
