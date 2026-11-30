# Task 305 neural reranking evaluation

Task 305 adds optional CPU cross-encoder reranking over authorized parent candidates. An internal caller can select a first stage and retain the original evidence, rankings, and matching pair. The workspace began at `69ded3f` with the Task 304 changes present and uncommitted. The migration head remains `0005_lexical_retrieval`. [Architecture](../docs/architecture/15-reranking-and-query-understanding.md) · [Decision](../docs/adr/0015-neural-reranking-strategy.md) · [Task 304 results](hybrid-retrieval-evaluation.md)

## Reviewed models

| Candidate | Official revision | License | Architecture | Graph size | Verified model pair limit |
| --- | --- | --- | --- | --- | --- |
| MiniLM L6 v2 | `233902d25c440f23af6f7d6e94d2946bac0bee0a` | Apache-2.0 | BERT sequence classifier, 6 layers, width 384 | 91,011,230 bytes | 512 including three specials |
| MiniLM L12 v2 | `7b0235231ca2674cb8ca8f022859a6eba2b1c968` | Apache-2.0 | BERT sequence classifier, 12 layers, width 384 | 133,743,863 bytes | 512 including three specials |
| BGE reranker base | `2cfc18c9415c912f9d8155881c133215df768a70` | MIT | XLM-RoBERTa classifier, 12 layers, width 768 | 1,112,459,588 bytes | Upstream tokenizer declares 512. Loading and inference were omitted. |

MiniLM models use uncalibrated relevance logits, sorted descending, from official self-contained FP32 ONNX graphs. Both use the same uncased WordPiece tokenizer bytes, SHA-256 `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66`. The official BGE graph exceeds the existing verifier's 180 MB per-file budget by more than six times. The local Docker VM exposes 7.66 GiB, and the host has eight logical processors, about 15.8 GiB RAM and 40 GiB free before provisioning. BGE is unevaluated within the approved lightweight bundle format. [MiniLM L6 pinned card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/tree/233902d25c440f23af6f7d6e94d2946bac0bee0a) · [MiniLM L12 pinned card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L12-v2/tree/7b0235231ca2674cb8ca8f022859a6eba2b1c968) · [BGE pinned card](https://huggingface.co/BAAI/bge-reranker-base/tree/2cfc18c9415c912f9d8155881c133215df768a70)

The manifest pins each graph SHA-256 and upstream card, which carries the license attribution. Before redistribution, retain Apache license and attribution materials and honor downstream notice and modification requirements. The repository ships the pin manifest and source code. Verified model bytes remain in ignored local storage. MiniLM consumes ONNX Runtime 1.32.0, Tokenizers 0.23.3 and NumPy 2.4.6 from the existing optional CPU environment. Those three distributions occupy 119,535,204 installed bytes on Windows and 163,374,735 on Linux. [Model registry](../configs/reranker-models.json) · [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)

Provisioning verified the L6 bundle manifest as `16edfee63a9f6ff7fe2ab3f8629aaf204716b722f7602af3d627006af36a7ec3` and L12 as `3b03641e5d94eaefcc79a2da24fe14a85a9a83b778953f2ea574937d13ea5ce7`. Runtime loads verify the model and tokenizer bytes directly. The publishers trained both MiniLM classifiers on the English MS MARCO passage-ranking task. [Pinned L6 model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/blob/233902d25c440f23af6f7d6e94d2946bac0bee0a/README.md)

## Protocol

The evaluator uses the unchanged frozen Task 302 judgments, with 40 answerable and two unanswerable development queries and 20 answerable and two unanswerable regression-holdout queries. It captures governed PostgreSQL rank lists at depth 20. For each model it encodes the unique union of those authorized candidates once per query and replays lexical, semantic, equal-weight RRF and the Task 304 weighted RRF prefixes at depths 5, 10 and 20. Scoring the union once avoids repeating the same independent pair. A live reranking request verifies reconstruction and replay candidate membership for three cases per depth. Scores use maximum segment relevance, then original rank and parent identity as stable parent ties.

Rank selection orders development configurations by nDCG@10, Recall@3, MRR@10, supplemental exact precision, shallower depth and stable name. The held run reuses the frozen model and depth and compares the first-stage strategies at that depth. The regression queries have been used in earlier tasks. Precision uses relevant returns divided by the returned count up to K. Recall divides relevant returns by judged relevant parents. Candidate recall is the maximum attainable recall given the first-stage pool. Exact probes are reported separately. [Frozen judgments](../tests/fixtures/embedding/judgments-v1.json)

## Development selection and candidate reach

The frozen development choice was MiniLM L12 with five field-weighted lexical parents. Its 0.963 nDCG@10 was the best neural outcome. All tested candidate families and depths made all judged relevant parents reachable on development. The lexical path won the exact-reference precision tie-break. Depth five then won the smaller-pool tie-break. The regression holdout keeps the configuration frozen. Windows and Linux reproduced all reported ranking metrics on both splits. E5 remains the strongest measured ranking there, and neural reranking remains an optional experiment.

| Model | Candidate strategy | Depth | Mean candidate recall | Distinct parents | R@1 | MRR@10 | nDCG@10 | Improved / degraded / unchanged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| First stage | equal rrf | 10 | 1.000 | 27 | 0.800 | 0.912 | 0.930 | 0/0/40 |
| First stage | equal rrf | 20 | 1.000 | 29 | 0.800 | 0.912 | 0.930 | 0/0/40 |
| First stage | equal rrf | 5 | 1.000 | 26 | 0.800 | 0.912 | 0.930 | 0/0/40 |
| First stage | lexical | 10 | 1.000 | 29 | 0.725 | 0.871 | 0.902 | 0/0/40 |
| First stage | lexical | 20 | 1.000 | 29 | 0.725 | 0.871 | 0.902 | 0/0/40 |
| First stage | lexical | 5 | 1.000 | 26 | 0.725 | 0.871 | 0.902 | 0/0/40 |
| First stage | semantic | 10 | 1.000 | 28 | 0.850 | 0.938 | 0.949 | 0/0/40 |
| First stage | semantic | 20 | 1.000 | 29 | 0.850 | 0.938 | 0.949 | 0/0/40 |
| First stage | semantic | 5 | 1.000 | 27 | 0.850 | 0.938 | 0.949 | 0/0/40 |
| First stage | weighted rrf | 10 | 1.000 | 28 | 0.850 | 0.938 | 0.949 | 0/0/40 |
| First stage | weighted rrf | 20 | 1.000 | 29 | 0.850 | 0.938 | 0.949 | 0/0/40 |
| First stage | weighted rrf | 5 | 1.000 | 26 | 0.850 | 0.938 | 0.949 | 0/0/40 |
| MiniLM L12 | equal rrf | 10 | 1.000 | 27 | 0.875 | 0.950 | 0.963 | 4/0/36 |
| MiniLM L12 | equal rrf | 20 | 1.000 | 29 | 0.875 | 0.950 | 0.963 | 4/0/36 |
| MiniLM L12 | equal rrf | 5 | 1.000 | 26 | 0.875 | 0.950 | 0.963 | 4/0/36 |
| MiniLM L12 | lexical | 10 | 1.000 | 29 | 0.875 | 0.950 | 0.963 | 7/0/33 |
| MiniLM L12 | lexical | 20 | 1.000 | 29 | 0.875 | 0.950 | 0.963 | 7/0/33 |
| MiniLM L12 | lexical | 5 | 1.000 | 26 | 0.875 | 0.950 | 0.963 | 7/0/33 |
| MiniLM L12 | semantic | 10 | 1.000 | 28 | 0.875 | 0.950 | 0.963 | 3/1/36 |
| MiniLM L12 | semantic | 20 | 1.000 | 29 | 0.875 | 0.950 | 0.963 | 3/1/36 |
| MiniLM L12 | semantic | 5 | 1.000 | 27 | 0.875 | 0.950 | 0.963 | 3/1/36 |
| MiniLM L12 | weighted rrf | 10 | 1.000 | 28 | 0.875 | 0.950 | 0.963 | 3/1/36 |
| MiniLM L12 | weighted rrf | 20 | 1.000 | 29 | 0.875 | 0.950 | 0.963 | 3/1/36 |
| MiniLM L12 | weighted rrf | 5 | 1.000 | 26 | 0.875 | 0.950 | 0.963 | 3/1/36 |
| MiniLM L6 | equal rrf | 10 | 1.000 | 27 | 0.850 | 0.938 | 0.954 | 3/0/37 |
| MiniLM L6 | equal rrf | 20 | 1.000 | 29 | 0.850 | 0.938 | 0.954 | 3/0/37 |
| MiniLM L6 | equal rrf | 5 | 1.000 | 26 | 0.850 | 0.938 | 0.954 | 3/0/37 |
| MiniLM L6 | lexical | 10 | 1.000 | 29 | 0.850 | 0.938 | 0.954 | 6/0/34 |
| MiniLM L6 | lexical | 20 | 1.000 | 29 | 0.850 | 0.938 | 0.954 | 6/0/34 |
| MiniLM L6 | lexical | 5 | 1.000 | 26 | 0.850 | 0.938 | 0.954 | 6/0/34 |
| MiniLM L6 | semantic | 10 | 1.000 | 28 | 0.850 | 0.938 | 0.954 | 3/2/35 |
| MiniLM L6 | semantic | 20 | 1.000 | 29 | 0.850 | 0.938 | 0.954 | 3/2/35 |
| MiniLM L6 | semantic | 5 | 1.000 | 27 | 0.850 | 0.938 | 0.954 | 3/2/35 |
| MiniLM L6 | weighted rrf | 10 | 1.000 | 28 | 0.850 | 0.938 | 0.954 | 3/2/35 |
| MiniLM L6 | weighted rrf | 20 | 1.000 | 29 | 0.850 | 0.938 | 0.954 | 3/2/35 |
| MiniLM L6 | weighted rrf | 5 | 1.000 | 26 | 0.850 | 0.938 | 0.954 | 3/2/35 |

Candidate recall is a ceiling from the first-stage pool. The record count includes distinct parents seen anywhere in a method's frozen split. The synthetic corpus contains 29 parents. The development grid is reported above in full. The improvement counts compare each neural ranking with its own unchanged first stage.

## Ranking quality and regression holdout

| Split | Model | Candidate strategy | Depth | N | R@1 | R@3 | R@5 | R@10 | P@1 | P@3 | P@5 | P@10 | MRR@10 | nDCG@10 | Candidate recall | Distinct parents | Improved / degraded / unchanged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Development | First stage | equal rrf | 10 | 40 | 0.800 | 1.000 | 1.000 | 1.000 | 0.825 | 0.417 | 0.290 | 0.195 | 0.912 | 0.930 | 1.000 | 27 | 0/0/40 |
| Development | First stage | lexical | 10 | 40 | 0.725 | 1.000 | 1.000 | 1.000 | 0.750 | 0.421 | 0.323 | 0.278 | 0.871 | 0.902 | 1.000 | 29 | 0/0/40 |
| Development | First stage | lexical | 5 | 40 | 0.725 | 1.000 | 1.000 | 1.000 | 0.750 | 0.421 | 0.323 | 0.323 | 0.871 | 0.902 | 1.000 | 26 | 0/0/40 |
| Development | First stage | semantic | 10 | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.195 | 0.938 | 0.949 | 1.000 | 28 | 0/0/40 |
| Development | First stage | weighted rrf | 10 | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.195 | 0.938 | 0.949 | 1.000 | 28 | 0/0/40 |
| Development | MiniLM L12 | equal rrf | 5 | 40 | 0.875 | 1.000 | 1.000 | 1.000 | 0.900 | 0.417 | 0.290 | 0.290 | 0.950 | 0.963 | 1.000 | 26 | 4/0/36 |
| Development | MiniLM L12 | lexical | 5 | 40 | 0.875 | 1.000 | 1.000 | 1.000 | 0.900 | 0.421 | 0.323 | 0.323 | 0.950 | 0.963 | 1.000 | 26 | 7/0/33 |
| Development | MiniLM L12 | semantic | 5 | 40 | 0.875 | 1.000 | 1.000 | 1.000 | 0.900 | 0.417 | 0.290 | 0.290 | 0.950 | 0.963 | 1.000 | 27 | 3/1/36 |
| Development | MiniLM L12 | weighted rrf | 5 | 40 | 0.875 | 1.000 | 1.000 | 1.000 | 0.900 | 0.417 | 0.290 | 0.290 | 0.950 | 0.963 | 1.000 | 26 | 3/1/36 |
| Development | MiniLM L6 | equal rrf | 5 | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.290 | 0.938 | 0.954 | 1.000 | 26 | 3/0/37 |
| Development | MiniLM L6 | lexical | 5 | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.421 | 0.323 | 0.323 | 0.938 | 0.954 | 1.000 | 26 | 6/0/34 |
| Development | MiniLM L6 | semantic | 5 | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.290 | 0.938 | 0.954 | 1.000 | 27 | 3/2/35 |
| Development | MiniLM L6 | weighted rrf | 5 | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.290 | 0.938 | 0.954 | 1.000 | 26 | 3/2/35 |
| Regression holdout | First stage | equal rrf | 10 | 20 | 0.800 | 1.000 | 1.000 | 1.000 | 0.800 | 0.333 | 0.200 | 0.100 | 0.900 | 0.926 | 1.000 | 28 | 0/0/20 |
| Regression holdout | First stage | lexical | 10 | 20 | 0.650 | 0.950 | 1.000 | 1.000 | 0.650 | 0.342 | 0.250 | 0.197 | 0.813 | 0.861 | 1.000 | 28 | 0/0/20 |
| Regression holdout | First stage | lexical | 5 | 20 | 0.650 | 0.950 | 1.000 | 1.000 | 0.650 | 0.342 | 0.250 | 0.250 | 0.813 | 0.861 | 1.000 | 27 | 0/0/20 |
| Regression holdout | First stage | semantic | 10 | 20 | 0.850 | 1.000 | 1.000 | 1.000 | 0.850 | 0.333 | 0.200 | 0.100 | 0.917 | 0.938 | 1.000 | 27 | 0/0/20 |
| Regression holdout | First stage | weighted rrf | 10 | 20 | 0.800 | 1.000 | 1.000 | 1.000 | 0.800 | 0.333 | 0.200 | 0.100 | 0.892 | 0.920 | 1.000 | 27 | 0/0/20 |
| Regression holdout | MiniLM L12 | equal rrf | 5 | 20 | 0.750 | 1.000 | 1.000 | 1.000 | 0.750 | 0.333 | 0.200 | 0.200 | 0.875 | 0.908 | 1.000 | 26 | 0/1/19 |
| Regression holdout | MiniLM L12 | lexical | 5 | 20 | 0.750 | 1.000 | 1.000 | 1.000 | 0.750 | 0.358 | 0.250 | 0.250 | 0.875 | 0.908 | 1.000 | 27 | 3/0/17 |
| Regression holdout | MiniLM L12 | semantic | 5 | 20 | 0.750 | 1.000 | 1.000 | 1.000 | 0.750 | 0.333 | 0.200 | 0.200 | 0.875 | 0.908 | 1.000 | 24 | 1/2/17 |
| Regression holdout | MiniLM L12 | weighted rrf | 5 | 20 | 0.750 | 1.000 | 1.000 | 1.000 | 0.750 | 0.333 | 0.200 | 0.200 | 0.875 | 0.908 | 1.000 | 26 | 1/1/18 |

Compared with the E5 depth-10 baseline by per-query nDCG@10, the frozen neural choice improved 3, degraded 1 and tied 36 development queries. It improved 1, degraded 2 and tied 17 regression queries. MiniLM L12 improved its own lexical ranking on seven development and three regression queries, with zero regressions in that comparison.

### Per-category results

| Split | Category | N | Field lexical nDCG@10 | E5 nDCG@10 | Equal RRF nDCG@10 | Weighted RRF nDCG@10 | Selected L12 nDCG@10 | Selected Recall@1 | Selected candidate recall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Development | access | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | acronym | 2 | 0.815 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | aml | 1 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | credit | 1 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | date | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | direct | 4 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | hard_negative | 7 | 0.665 | 0.789 | 0.736 | 0.789 | 0.789 | 0.429 | 1.000 |
| Development | multiple | 2 | 0.960 | 0.898 | 0.898 | 0.898 | 1.000 | 0.500 | 1.000 |
| Development | numeric | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | paraphrase | 5 | 0.852 | 1.000 | 0.926 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | regulatory | 1 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | section | 4 | 0.908 | 0.908 | 0.908 | 0.908 | 1.000 | 1.000 | 1.000 |
| Development | table | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | version | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | access | 1 | 0.431 | 1.000 | 0.631 | 0.631 | 0.631 | 0.000 | 1.000 |
| Regression holdout | acronym | 2 | 0.815 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | credit | 1 | 0.631 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | hard_negative | 4 | 0.631 | 0.690 | 0.723 | 0.690 | 0.631 | 0.000 | 1.000 |
| Regression holdout | numeric | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | paraphrase | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | regulatory | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | section | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | table | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

### Where the ranking changed

| Split | Query | Judged parents | Lexical first-stage top three | L12 top three | E5 top three | nDCG delta against E5 |
| --- | --- | --- | --- | --- | --- | --- |
| Development | settlement-4 | failtrade (2) | cutoff, failtrade, secpayment | cutoff, failtrade, tokeninternal | failtrade, cutoff, secpayment | -0.369 |
| Development | aml-4 | aml (2) | cashvariance, aml, staff | aml, cashvariance, cutoff | cashvariance, aml, credit | 0.369 |
| Development | credit-5 | credit (2) | collateral, credit, creditapp | credit, collateral, creditapp | collateral, credit, creditapp | 0.369 |
| Development | record-5 | notarized (1), retention (2) | retention, notarized, versionnew | retention, notarized, versionnew | notarized, retention, versionnew | 0.203 |
| Regression holdout | verification-4 | kyc (2) | marketing, kyc | marketing, kyc | kyc, marketing, emails | -0.369 |
| Regression holdout | disputes-1 | dispute (2) | tokenpublic, marketing, cutoff | tokenpublic, dispute, emails | dispute, tokenpublic, marketing | -0.369 |
| Regression holdout | allowance-4 | allowance (2) | allowancecalc, allowance, phase2-ruled | allowancecalc, allowance, phase2-ruled | allowancecalc, phase2-ruled, allowance | 0.131 |

The holdout losses came from `verification-4` and `disputes-1`, where E5 put the judged KYC and dispute records first. The neural lexical pipeline put each second. On `allowance-4` the judged allowance policy rose from E5 rank three to lexical and L12 rank two. Development showed the reverse pattern on some questions, including first-place gains for `aml-4` and `credit-5` compared with E5.

### Exact references and unauthorized returns

The supplemental suite has 16 probes, of which 14 have a judged literal match. It includes circular suffixes, policy identifiers, sections, periods, signed amounts, thresholds and historical policies. The two remaining references have no eligible literal match. A neural score never creates a candidate outside the first-stage pool.

| Method and depth | Expected first / answerable probes | Relevant / all probe returns | Precision | Unauthorized / all evaluated returns in development | Unauthorized / all evaluated returns on holdout |
| --- | --- | --- | --- | --- | --- |
| First stage equal rrf 10 | 14/14 | 14/29 | 0.483 | 0/403 | 0/249 |
| First stage lexical 10 | 14/14 | 14/14 | 1.000 | 0/254 | 0/159 |
| First stage lexical 5 | 14/14 | 14/14 | 1.000 | 0/183 | 0/110 |
| First stage semantic 10 | 12/14 | 14/29 | 0.483 | 0/403 | 0/249 |
| First stage weighted rrf 10 | 14/14 | 14/29 | 0.483 | 0/403 | 0/249 |
| MiniLM L12 equal rrf 5 | 14/14 | 14/29 | 0.483 | 0/218 | 0/139 |
| MiniLM L12 lexical 5 | 14/14 | 14/14 | 1.000 | 0/183 | 0/110 |
| MiniLM L12 semantic 5 | 14/14 | 14/29 | 0.483 | 0/218 | 0/139 |
| MiniLM L12 weighted rrf 5 | 14/14 | 14/29 | 0.483 | 0/218 | 0/139 |

Lexical candidate generation preserved precision on exact references. E5 and both RRF variants yielded the same near-match candidates seen in Task 304. Neural scoring could improve which exact result ranked first. Removing near matches requires a trusted candidate restriction such as the existing guard.

### Unanswerable cases

None of the four frozen cases had a judged relevant parent. Neural logit ranges describe the returned candidates and deliver no answerability decision.

| Split | Query | Field lexical candidates | E5 candidates | Selected candidates | Selected logit min to max |
| --- | --- | --- | --- | --- | --- |
| Development | no-safe-date | 0 | 0 | 0 | empty |
| Development | no-internal-export | 4 | 10 | 4 | -11.311 to -9.406 |
| Regression holdout | no-such-metric | 2 | 10 | 2 | -11.254 to -10.802 |
| Regression holdout | no-values | 6 | 10 | 5 | -11.323 to -11.285 |

## CPU latency and memory

Both environments ran the two-thread FP32 CPU profiles. A process-level peak includes E5 indexing, publication, retrieval and model inference. Development scores used 42 frozen queries and 16 supplemental probes per model. Batch trials used the same captured pair list with five repetitions per batch size. No percentile estimates are inferred from the three live end-to-end cases per depth. Windows and Linux reranker experiments ran in sequence on the same host.

| Platform | Model | Cold load ms | Pairs / requests | Median pair preparation ms | Median inference ms per request | Mean ms per pair | Batch pairs/s at 1 / 4 / 8 | Peak RSS MiB | Artifact bytes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| linux | MiniLM L12 | 3353.7 | 777/58 | 21.9 | 744.9 | 42.9 | 27.0 / 27.0 / 26.2 | 848.5 | 134458935 |
| linux | MiniLM L6 | 2430.5 | 777/58 | 21.8 | 423.0 | 24.0 | 51.1 / 54.5 / 53.6 | 723.3 | 91726299 |
| windows | MiniLM L12 | 1662.9 | 777/58 | 37.5 | 1145.2 | 62.3 | 16.7 / 17.7 / 18.5 | 818.1 | 134458935 |
| windows | MiniLM L6 | 1120.0 | 777/58 | 38.6 | 557.0 | 31.1 | 35.5 / 36.9 / 38.3 | 685.8 | 91726299 |

| Platform | Depth | N | First stage ms | Source reconstruction ms | Authorization ms | Preparation ms | Inference ms | Aggregation ms | End-to-end ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| linux | 5 | 3 | 638.16 | 1.12 | 214.21 | 9.72 | 211.10 | 0.13 | 1078.14 |
| linux | 10 | 3 | 604.68 | 1.27 | 383.20 | 16.15 | 524.23 | 0.16 | 1514.34 |
| linux | 20 | 3 | 585.16 | 1.76 | 439.19 | 19.27 | 430.76 | 0.18 | 1530.67 |
| windows | 5 | 3 | 1551.06 | 1.19 | 527.12 | 11.39 | 279.46 | 0.15 | 2382.16 |
| windows | 10 | 3 | 1559.82 | 1.86 | 1028.46 | 21.07 | 707.87 | 0.26 | 3317.49 |
| windows | 20 | 3 | 1516.57 | 1.75 | 1151.21 | 25.14 | 943.67 | 0.23 | 3579.90 |

Stage medians are computed independently. Reconstruction is part of first-stage time. Combined Task 303 branch capture, including the evaluator's scope check, had development medians of 1846.5 ms on Linux and 4572.0 ms on Windows. Local conditions and the small corpus limit generalization.

### Segment-count probe

A deliberately irrelevant synthetic source was scored as a one-pair parent and then extended with unrelated passages to make four pairs. Windows and Linux reported the same values to six decimal places. The maximum moved from −11.127668 to −10.712620 for L6 and from −11.122754 to −10.638118 for L12. Adding irrelevant segments raised the maximum in this controlled example. The result supports retaining segment-count diagnostics. A broader independent review is needed to estimate the ranking impact on long evidence.

## Evidence and failure boundaries

Real PostgreSQL tests exercise both hybrid ranking and model-facing authorization. A deliberately stronger Internal candidate and unreviewed partial or failed evidence could not reach the pair scorer. The verified Public table retained its original rows and physical page. An incompatible generation alias failed before inference. Optional fallback returns original ranks only for explicit model unavailability and preserves first-stage diagnostics. Missing or corrupt artifact loading, incompatible generation, pair budget overflow and stale source errors have separate safe outcomes. Informational query flags and the opt-in exact guard reuse Task 304. No abbreviation aliases, date interpretation or search-scope modifications occur.

## Validation and regressions

| Release check | Windows 11 x64 | Linux x64 |
| --- | --- | --- |
| Non-database suite | 264 passed, 64 deselected, 91.08% | 264 passed, 64 deselected, 91.19% |
| Full suite with required PostgreSQL | 328 passed, 93.48%, zero required skips | 328 passed, 93.55%, zero required skips |
| Genuine E5 checks | 3 passed in 6.23 s | 3 passed in 9.62 s |
| Genuine MiniLM L6 and L12 checks | 3 L6 and 3 L12 passed | 3 L6 and 3 L12 passed |
| Runtime, development and optional CPU dependency audits | All three passed | All three passed |

The original 320 test cases are retained. Task 305 adds seven ordinary unit tests and one PostgreSQL integration test. The initial local collection caught a duplicate test-module basename. Renaming the integration module resolved it. An early unit coverage run reached 89.23% and failed the 90% gate. Tests for verified runtime loading, score validation, ordering and orchestration success raised coverage with the original gate unchanged. The designated model tests use both genuine ONNX graphs and test a valid 512-token pair and rejected query overflow.

Native PDF and OCR reruns matched 14/14 page states, 9/9 native table cells, 12/12 expected OCR text pages and 36/36 OCR regions, with six character errors over 979 and one word error over 127. All three chunking strategies preserved 14,585/14,585 reference characters and 99/99 table cells. The previous E5 holdout reproduced nDCG@10 of 0.938. The Task 303 regression reproduced lexical 0.861 and E5 0.938. The fresh Task 304 runs reproduced weighted RRF 0.949 on development and 0.920 on holdout.

The Linux evaluator ran with `--network none` on both containers and a shared PostgreSQL Unix socket. Model bundles were read-only. Windows used the native Python and CPU runtime against disposable loopback PostgreSQL. E5 and MiniLM model tests also block Python socket connections. The current migration chain reached `0005_lexical_retrieval` in disposable tests. The existing development database and volume retained their initial revision and creation timestamp. The standard application image built and passed the API, worker, migration and network-disabled OCR checks. It runs as UID/GID 10001, measures 337,842,758 bytes, and has image ID `sha256:f511203cc00360710389f6ca51aad792a6651c2c245cf075d9a7d74a7d510fa2`.

Local checks verified all 187 relative Markdown link targets and 14 Mermaid diagrams, common credential patterns, excluded model and private artifact paths, and Git whitespace. The package constraints, migration files, judgments and coverage configuration were unchanged.

Hosted runs 46075703018 and 46119946098 failed before starting any jobs. Task 304 fixed the local workflow context error, and the current workflow passes `actionlint` with required L6 and L12 steps. There is no remote execution evidence for the current working tree. Task 304 became the committed baseline at `cb5609d` during the work. Task 305 remains uncommitted on `Rag`, tracking `origin/Rag`. [Task 303 hosted run](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46119946098)

### Reproduction commands

Set the E5 evaluation model root to `models/task302` and the cross-encoder root to `models/task305`. Use `BANKINTEL_EMBEDDING_MODEL=e5` or `BANKINTEL_RERANKER=minilm-l6` and `minilm-l12` for the relevant designated runtime tests. Run all writes to explicitly disposable PostgreSQL with the existing marker. The Linux full suite uses `--database-service`. The offline evaluator mounts both model roots read-only.

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m alembic history
python -m alembic upgrade head
python scripts/evaluate_native_pdfs.py --repeats 1 --output <scratch>/native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output <scratch>/chunks.json
python -m scripts.provision_embedding --model e5 --root models/task302
python -m pytest tests/embedding_runtime.py -q
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output <scratch>/e5.json
python -m scripts.evaluate_retrieval --split held --selected-profile english-field --model-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/retrieval-held.json
python -m scripts.evaluate_hybrid --split dev --model-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/hybrid-dev.json
python -m scripts.evaluate_hybrid --split held --selection <scratch>/hybrid-dev.json --model-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/hybrid-held.json
python -m scripts.provision_reranker --model minilm-l6 --root models/task305
python -m scripts.provision_reranker --model minilm-l12 --root models/task305
python -m pytest tests/reranker_runtime.py -q -s
python -m scripts.evaluate_reranking --split dev --model-root models/task305 --embedding-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/rerank-dev.json
python -m scripts.evaluate_reranking --split held --selection <scratch>/rerank-dev.json --model-root models/task305 --embedding-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/rerank-held.json
python scripts/audit_dependencies.py constraints-windows-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build -t bankintel-ai:task305-app .
python scripts/validate_container.py --image bankintel-ai:task305-app --skip-build
actionlint -color
git diff --check
git status --short --branch
```

## Files and Task 306 handoff

- Added the model registry, operator provisioning and evaluation scripts. Shared the existing artifact-verification boundary. Added reranking contracts, tokenizer pair preparation, a CPU ONNX provider and internal orchestration under `src/bankintel/retrieval/`.
- Added focused unit, PostgreSQL and mandatory real-model tests. Extended the required optional CPU CI job to provision and exercise MiniLM L6 and L12. Existing E5, database, coverage, OCR, audit and non-root validation remain part of the workflow.
- Added ADR 0015, architecture 15 and this report. Updated README, roadmap, runbook and debt register.

Task 306 can consume the ordered parent results with first-stage and neural information and exact source locations. The model-bearing service is experimental until evaluated on independent, governed examples and representative CPU loads.
