
# Task 302 embedding model evaluation

E5 small v2 is the provisional BankIntel model. It led the development comparison by nDCG@10 and MRR@10 and reached 0.938 nDCG@10 on the separately held-out questions. The implementation uses the existing evidence eligibility and chunk contracts, verified offline CPU encoding, bounded model-specific segments and transactional pgvector publication. [Architecture](../docs/architecture/12-embedding-generation-and-indexing.md) · [Decision](../docs/adr/0012-embedding-model-and-vector-index-strategy.md)

## Baseline and verified candidates

The starting branch was `Rag` at Task 301 commit `695c105`. The Task 301 evidence selection, immutable chunk identities and oversized row rules are the upstream source of the indexed representations. The original baseline had 274 tests. The local Windows host had eight logical CPUs, 16.98 GB physical RAM and about 44 GB free on the workspace drive during preflight. Docker reported eight CPUs and 8.23 GB assigned RAM. All runs used CPU inference.

| Candidate | Revision | License | Dimensions / max tokens | Input convention | Pooling |
| --- | --- | --- | --- | --- | --- |
| BAAI/bge-small-en-v1.5 | `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` | MIT | 384 / 512 | Published natural-language search instruction for queries. Passage text uses its prepared context. | CLS followed by L2 |
| intfloat/e5-small-v2 | `ffb93f3bd4047442299a41ebb6fa998a38507c52` | MIT | 384 / 512 | `query: ` and `passage: ` prefixes. | Masked mean followed by L2 |
| sentence-transformers/all-MiniLM-L6-v2 | `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` | Apache-2.0 | 384 / 256 | Plain prepared query and passage text. | Masked mean followed by L2 |

The immutable model cards specify English task scope and the model-specific conventions. Retain the upstream notice and MIT terms for BGE and E5 when redistributing. Apache-2.0 redistribution requires its license and applicable notices. Keep local-use rights for evidence separate from model licensing. The [BGE revision](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a), [E5 revision](https://huggingface.co/intfloat/e5-small-v2/tree/ffb93f3bd4047442299a41ebb6fa998a38507c52), and [MiniLM revision](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41) were inspected directly.

The [registry](../configs/embedding-models.json) records size and SHA-256 for every graph, tokenizer and pinned card. Graph hashes were verified against the upstream large-file metadata. Git blob identities were verified for smaller upstream files before recording their SHA-256. BGE and E5 publish the same tokenizer bytes with SHA-256 `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66`. MiniLM's tokenizer SHA-256 is `be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037`. The provisioner verifies the pinned bytes before local publication. The runtime verifies them again and loads ONNX graphs from memory without custom remote code or serialized Python objects.

The runtime uses ONNX Runtime 1.32.0, tokenizers 0.23.3 and NumPy 2.4.6 with pinned supporting dependencies. All three candidate repositories provide compatible full-precision graphs, so the evaluation chose direct ONNX rather than installing PyTorch and Sentence Transformers. There is no quantization comparison.

## Corpus and judgments

The separately authored [fictional relevance specification](../tests/fixtures/embedding/judgments-v1.json) defines corpus `bankintel-fictional-banking-302-v1`, judgment version 1, SHA-256 `1f2dab4d4e82e4ef3b5be0de448e1ea38641cf026768d4809e5ecc7871a90675`. Every banking procedure and threshold is fictional. The pool includes the Phase 2 annotated synthetic ruled table as additional candidate evidence. Development and held-out questions use disjoint related groups, including paraphrases and policy versions. The same pool and eligibility rules apply to all candidates. The judgments were fixed before inference and did not use model rankings or independent human review.

Relevant grade 2 identifies direct evidence. Grade 1 identifies useful supporting evidence. Recall@K divides relevant parents retrieved by judged relevant parents. Precision@K divides hits by the eligible returned depth, capped at K. MRR@10 is the mean reciprocal first relevant rank, with zero when none appears in the top ten. nDCG@10 uses `2^grade - 1` gain and `log2(rank + 1)` discount relative to ideal order. Results are macro-averaged across answerable queries. Within a model, exact cosine uses the best eligible segment per parent and stable parent-ID tie-breaking. Access and version filters apply before ranking. Unanswerable questions are measured separately without treating similarity as a calibrated confidence score.

## Ranking quality and resource measurements

The development split contains 40 answerable and 2 unanswerable questions. The held-out split contains 20 answerable and 2 unanswerable questions. Each model embedded 29/29 authoritative parents. Normalized cosine rankings used one score per parent after eligibility filtering.

| Platform | Model | Split | N | R@1 | R@3 | R@5 | R@10 | MRR@10 | nDCG@10 | P@1 | P@5 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Windows | BGE | Development | 40 | 0.800 | 0.925 | 0.950 | 1.000 | 0.883 | 0.911 | 0.825 | 0.280 |
| Windows | E5 | Development | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.938 | 0.949 | 0.875 | 0.290 |
| Windows | MiniLM | Development | 40 | 0.725 | 0.975 | 0.975 | 1.000 | 0.861 | 0.891 | 0.750 | 0.285 |
| Linux | BGE | Development | 40 | 0.800 | 0.925 | 0.950 | 1.000 | 0.883 | 0.911 | 0.825 | 0.280 |
| Linux | E5 | Development | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.938 | 0.949 | 0.875 | 0.290 |
| Linux | MiniLM | Development | 40 | 0.725 | 0.975 | 0.975 | 1.000 | 0.861 | 0.891 | 0.750 | 0.285 |
| Windows | E5 | Held-out | 20 | 0.850 | 1.000 | 1.000 | 1.000 | 0.917 | 0.938 | 0.850 | 0.200 |
| Linux | E5 | Held-out | 20 | 0.850 | 1.000 | 1.000 | 1.000 | 0.917 | 0.938 | 0.850 | 0.200 |

The per-category table uses the isolated Linux comparison. Each development cell gives Recall@1 / nDCG@10 over the displayed number of answerable queries. The last column gives the separately scored E5 held-out result. A dash marks a category absent from that split.

| Category | Dev N | BGE dev | E5 dev | MiniLM dev | Held N | E5 held |
| --- | --- | --- | --- | --- | --- | --- |
| access | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1 | 1.000 / 1.000 |
| acronym | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 2 | 1.000 / 1.000 |
| aml | 1 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | ? | ? |
| credit | 1 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1 | 1.000 / 1.000 |
| date | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | ? | ? |
| direct | 4 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | ? | ? |
| hard_negative | 7 | 0.429 / 0.770 | 0.429 / 0.789 | 0.286 / 0.736 | 4 | 0.250 / 0.690 |
| multiple | 2 | 0.500 / 1.000 | 0.500 / 0.898 | 0.500 / 0.898 | ? | ? |
| numeric | 5 | 0.800 / 0.877 | 1.000 / 1.000 | 0.600 / 0.789 | 3 | 1.000 / 1.000 |
| paraphrase | 5 | 0.800 / 0.871 | 1.000 / 1.000 | 0.800 / 0.900 | 3 | 1.000 / 1.000 |
| regulatory | 1 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 2 | 1.000 / 1.000 |
| section | 4 | 0.750 / 0.829 | 0.750 / 0.908 | 0.500 / 0.815 | 2 | 1.000 / 1.000 |
| table | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 2 | 1.000 / 1.000 |
| version | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | ? | ? |

Unanswerable cases were excluded from the ranking-quality denominators. These top similarities are descriptive, with candidate counts measured after access and effective-date filtering.

| Development or held-out query | Eligible parents | BGE | E5 | MiniLM |
| --- | --- | --- | --- | --- |
| no-safe-date | 0 | ? | ? | ? |
| no-internal-export | 11 | 0.590 | 0.802 | 0.348 |
| no-such-metric | 28 | ? | 0.796 | ? |
| no-values | 28 | ? | 0.776 | ? |

Warm timings use five repeats on the same first passage and first eight passages. Cold load includes integrity verification, tokenizer setup and session initialization in a fresh process. Peak RSS is process high water, including stress inputs. Measurements came from the same host and can vary with load.

| Platform | Model | Threads | Cold ms | Single ms | Batch 8 ms | Passages/s | Peak MiB | Bundle bytes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Windows | BGE | 2 | 2117.8 | 34.8 | 310.7 | 25.8 | 630.1 | 133,899,669 |
| Windows | E5 | 2 | 1088.7 | 53.8 | 530.0 | 15.1 | 640.6 | 133,872,655 |
| Windows | MiniLM | 2 | 869.3 | 19.7 | 165.9 | 48.2 | 371.3 | 90,881,963 |
| Linux | BGE | 2 | 9015.8 | 101.3 | 790.3 | 10.1 | 684.4 | 133,899,669 |
| Linux | E5 | 2 | 4129.9 | 51.0 | 515.2 | 15.5 | 695.2 | 133,872,655 |
| Linux | MiniLM | 2 | 3350.6 | 63.3 | 703.5 | 11.4 | 389.2 | 90,881,963 |

E5 at one Linux CPU thread measured 3.1 passages/s and 2549.0 ms per batch, versus 15.5 passages/s and 515.2 ms with two threads. The two-thread configuration was selected before held-out scoring.

The Windows optional dependency-only target used about 145.4 MiB uncompressed. The Linux CPU image added about 209.3 MiB over its local application base, including pip bootstrap and supporting libraries.

MiniLM provided the smaller model and memory profile. E5 led local development relevance and satisfied the 512-token passage budget, so it was selected provisionally despite the resource trade-off.

### Actual tokenizer counts

| Model | Query tokens | Passage tokens | Dense row parent / max segment | Dense row segments | Dense text parent / max segment | Dense text segments |
| --- | --- | --- | --- | --- | --- | --- |
| BGE | 19?29 | 10?82 | 1162 / 512 | 6 | 279 / 279 | 6 |
| E5 | 13?23 | 12?84 | 1164 / 512 | 6 | 281 / 281 | 6 |
| MiniLM | 11?21 | 10?82 | 1162 / 256 | 8 | 279 / 255 | 12 |

The dense table had two authoritative chunks under every model. E5 mapped 5 derived inputs to explicit cell coordinates. The original Task 301 oversized-row fixture can fit E5 because its extreme unbroken string maps to an unknown token. The Task 301 long-text stress produced 7 unknown tokens under E5.

## Token budgets and provenance

The real tokenizer counts ONNX inputs with special tokens, the published goal prefix, section headings and repeated table context. The adapter keeps any full input that fits. It derives text subspans and row or cell representations for oversized inputs. The original chunk ID remains the common scoring and citation identity. The dense financial case retained original row and cell references with a bounded representation for the long description and the separate exact signed amount. The real-model tests reconstructed every long-cell source character and checked that the final paragraph text survived without truncation.

WordPiece can map extremely long artificial unbroken strings to an unknown token. The Task 301 stress fixtures expose this limitation without deleting original evidence. Raw source lengths and actual tokens can differ substantially. The method carries precise coordinates but can only represent evidence encoded by the chosen tokenizer.

## PostgreSQL and release validation

Generations bind the model space, exact chunk set, immutable accepted version and selected run, plus all configuration fingerprints. PostgreSQL constraints enforce vector dimensions and norm. The deferred seal check keeps partial generations from committing. Focused PostgreSQL tests covered concurrent replay, materially conflicting replay, a new revision and configuration, source reconstruction, failed and unreviewed partial run rejection, and permitted exact cosine comparisons across two access scopes and equal-dimension model revisions.

The corpus size is small enough for exact cosine validation. PostgreSQL deduplicates by parent and uses an eligibility-filtered model space. HNSW creation time, size and ANN recall are inapplicable because this task uses exact search. The migration adds an ordinary relational B-tree for space and access selection. [pgvector documentation](https://github.com/pgvector/pgvector/tree/v0.8.7)


The Windows exact-distance benchmark had a median of 32.671 ms and Linux had a median of 10.170 ms over 20 calls each, including session and database overhead. The query started with three explicitly allowed generation IDs holding six vectors. The Public filter and exact model ID left two vectors. PostgreSQL returned distances 0.0 and 0.4 for the known unit-vector inputs. The generation B-tree and evidence heap each occupied 16,384 bytes in the disposable fixture database. These are small local workloads.

| Command | Observed result |
| --- | --- |
| `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src migrations scripts` | Passed on Windows and Linux. Strict MyPy checked 72 source files. |
| `python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q` | 237 passed on each platform. Coverage was 91.77% on Windows and 91.91% on Linux. |
| `python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs -s` | 291 passed on each platform, with no required skips. Coverage was 93.26% on Windows and 93.40% on Linux. The Linux disposable service used `--database-service` and verified its marker and tmpfs. |
| `python -m pytest tests/embedding_runtime.py -q` | Three genuine selected-model checks passed separately on each platform, covering real prefixes and special tokens, normalization and single-versus-batch agreement, long cells, and dense text. |
| `python -m scripts.provision_embedding --model e5 --root <private-root>` | Fresh provisioning passed with E5 revision `ffb93f3bd4047442299a41ebb6fa998a38507c52` and manifest SHA-256 `9c77d9d0f0dcc5cb9b3bda9b270acf52368bd4a7806828f9fadbd6e0d320e040`. |
| `python -m scripts.evaluate_embeddings --model <bge/e5/minilm> --split dev --threads 2 --output <local-json>` | Actual comparative model inference on Windows and network-disabled Linux. E5 was run separately with `--split held` after selection and with `--threads 1` on Linux for a development workload comparison. |
| `python scripts/evaluate_native_pdfs.py --repeats 1` and `python scripts/evaluate_ocr.py --require-engine` | Native PDF matched 14/14 outcomes and 9/9 table cells. OCR recognized 12/12 text pages, with 6/979 character edits, 1/127 word edits and 36/36 physical-page and region matches. |
| `python -m scripts.evaluate_chunks --repeats 5` on Windows and `--repeats 1` on Linux | Task 301 reproduced 14,585/14,585 text positions and 99/99 cells for all three strategies. |
| `python -m scripts.benchmark_ingestion` | Windows and Linux each passed both worker slot variants with 9/9 expected terminal jobs and zero duplicate versions/runs or lost jobs. Linux used `--database-service`. Existing persistence round trips passed. |
| `python -m alembic history` and disposable migration tests | The chain ends at `0004_versioned_embeddings`. Upgrades, stepwise downgrades and re-upgrade verified the older tables and pgvector. |
| `docker build --progress plain -t bankintel-ai:task302-app-final .` and `python scripts/validate_container.py --image bankintel-ai:task302-app-final --skip-build` | Standard image built and verified the explicit migration, non-root API and worker, production endpoint settings and graceful shutdown. The network-disabled OCR command passed. |
| `docker build -f Dockerfile.embedding --build-arg APP_IMAGE=bankintel-ai:task302-app-final -t bankintel-ai:task302-embedding-final .` | See the packaged runtime result below. |
| `python scripts/audit_dependencies.py constraints-windows-py311.txt` and with `--dev`. Repeat with Linux pins. `python -m pip_audit --no-deps -r constraints-embedding-py311.txt` on both platforms. | See the final audit result below. |

The Linux evaluator explicitly ran with `docker run --pull never --rm --network none --read-only --tmpfs /tmp:mode=1777 --workdir /work`, read-only mounts for scripts, configs, model files and synthetic fixtures, and `python -m scripts.evaluate_embeddings --model e5 --split held` inside the packaged runtime. Windows inference used the verified local provider with runtime telemetry disabled and a socket guard in the mandatory tests.

The development database was queried read-only at `0003_durable_ingestion`. Its persistent volume retained the original `2026-11-25T23:38:22Z` creation timestamp. Disposable validation containers were independent. Documentation checks resolved 149 Markdown links and parsed 11 Mermaid diagrams. Git whitespace, ignored credential and artifact paths, and tracked model-weight checks passed.

GitHub returned zero workflow runs for Task 301 commit `695c105cc7f5a6d0a14ecbac9aca8e14a0a502cd`. Task 302 adds an explicit Windows/Linux hosted job that requires model provisioning, genuine tests and held-out evaluation. The hosted job has yet to run for this local working tree. The work remains uncommitted on `Rag`.


The final application image ID was `sha256:64805486114d862fc312fdf6ba18814362e6108e52175d76705f8a76b7e3ba4c` at 337,563,489 bytes. The CPU image ID was `sha256:ad60ac2503399b652434ceb5586836136b4b730bc3d67a58c592ff56b5ef2e6c` at 557,069,654 bytes. Both ran as UID/GID 10001. The packaged E5 held-out metrics matched the Windows run. ONNX Runtime emitted an in-memory device-ID fallback warning under the read-only Linux container. The container's network was disabled and the adapter explicitly disables telemetry events before opening a model.

The runtime, development and optional CPU dependency audits reported no known Python package vulnerabilities on either platform. These scans cover published Python package advisories. Test collection preserved all 274 original identifiers and added 17 tests to the base suite, plus three explicitly invoked real-model tests. The CI YAML parsed with both model-validation matrix entries present.

## Changed files and handoff

- Added the `src/bankintel/embeddings/` package with artifact provisioning, model and vector contracts, token-aware input preparation, CPU inference, SQLAlchemy schema and publication services.
- Added `configs/embedding-models.json`, optional CPU constraints, `Dockerfile.embedding`, migration `0004_versioned_embeddings`, the benchmark/evaluation and provisioning scripts, frozen relevance fixtures, pure tests, genuine model tests and PostgreSQL integration tests.
- Extended the CI workflow, package extras, unit coverage profile for the two new SQL-only modules, Alembic metadata, migration regression and container revision checks. The PostgreSQL suite retains the all-source coverage gate. Updated README, roadmap, local runbook and technical debt. Added this report, ADR 0012 and the embedding architecture.

Task 303 can use an explicit sealed generation and its verified parent/cell mappings. Authorization and effective-date checks must be applied to the selected generation before candidate ranking and again when resolving source evidence. Retrieval measurements here describe a small fiction-only corpus and leave independent domain judgments, larger-scale ANN measurement, and production retrieval to their scheduled work.
