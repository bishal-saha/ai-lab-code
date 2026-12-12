# Results: Keywords Still Matter

Run on 2026-12-11 on an AMD Ryzen 5 3600X 6-Core Processor (12 logical CPUs, 30.3 GB RAM, no GPU). Python 3.12.14, fastembed 0.9.1, rank-bm25 0.2.2, ONNX Runtime 1.32.0, numpy 2.5.5. This run took 22.7 s (bge-base, bge-small document embeddings loaded from the cache of an earlier run). Cost: $0, no API keys. Every number below is generated from [`results/results.json`](results/results.json) by `src/hybrid_retrieval/report.py`; per-query scores are in [`results/per_query.csv`](results/per_query.csv).

## The headline

**Adding BM25 did not reliably improve the top 10, but it did widen the net for queries with exact tokens, and only while the dense model was the small one.**

1. **Plain RRF hybrid did not beat dense alone on nDCG@10 on either dataset.** With bge-small, RRF minus dense was -0.007 (95% CI -0.034 to +0.019) on SciFact and +0.002 (95% CI -0.014 to +0.018) on NFCorpus. With bge-base it was -0.020 (95% CI -0.048 to +0.005) on SciFact and -0.018 (95% CI -0.033 to -0.004) on NFCorpus: equal-weight rank fusion pulled a stronger dense ranking down towards BM25's.
2. **Where BM25 helped was recall@100, on exact-token queries, with the small model.** On SciFact, RRF lifted bge-small's recall@100 from 0.942 to 0.968; on the exact-token queries the change was +0.037 (95% CI +0.010 to +0.068), with 7 queries gaining and 0 losing (sign test p = 0.016). On natural-language queries it was +0.009 (95% CI -0.018 to +0.037). With bge-base the gain was gone: +0.003 (95% CI -0.014 to +0.020) on SciFact.
3. **BM25 alone trails dense by less on exact-token queries.** Against bge-small, BM25 minus dense nDCG@10 was -0.027 (95% CI -0.073 to +0.019) on SciFact exact-token queries against -0.077 (95% CI -0.137 to -0.017) on natural-language ones; on NFCorpus, +0.020 (95% CI -0.050 to +0.095) against -0.038 (95% CI -0.060 to -0.016). The direction matches the usual claim, but each exact-token interval includes zero, and NFCorpus has only 47 such queries.
4. **A dense-heavy weighted fusion was the best combination, by a small margin.** Weighted fusion with alpha 0.7 (70% dense) against dense: +0.013 (95% CI -0.001 to +0.027) and +0.014 (95% CI +0.006 to +0.023) with bge-small on SciFact and NFCorpus; +0.017 (95% CI +0.002 to +0.032) and +0.010 (95% CI +0.003 to +0.017) with bge-base. Three of the four intervals exclude zero, but the sign test is significant in only one (p = 0.046, NFCorpus with bge-small), and alpha 0.7 is the best of three values picked on the same test queries, so treat it as a lead to check on your own data, not a setting.
5. **The bigger embedder was worth more than any fusion.** bge-base alone scored 0.743 / 0.374 nDCG@10 on SciFact / NFCorpus; the best bge-small hybrid scored 0.729 / 0.358. The bigger model costs more to embed with: see the timings.

Sanity check: BM25 scored 0.667 nDCG@10 on SciFact and 0.314 on NFCorpus, in the range published for BM25 baselines on these two BEIR datasets, so the pipeline (parsing, qrels, metrics) is not off by a bug.

## What this does and doesn't show

- **Two small English, biomedical datasets** (5,183 and 3,633 abstracts). Exact tokens in a product catalogue, a codebase or log lines may behave differently.
- **One embedding family** (BGE small and base) on the CPU, with exact search. A production ANN index adds its own recall loss, which a BM25 leg might partly offset; that is not measured here.
- **No reranker.** Recall@100 gains would only reach the top 10 through a reranker or an LLM that reads the candidates.
- **One BM25 setup**: rank-bm25 defaults, no stemming, a fixed stopword list. A tuned BM25 (Lucene, stemming) would be a stronger leg.
- **Many comparisons.** Each table row is its own test; with this many, a few p-values near 0.05 are expected by chance. The query-group split is a rule written in code, not a human judgement of what counts as an identifier.

## Datasets

| Dataset | Source | SHA-256 of zip | Documents | Test queries | Positive qrels | Grades |
|---|---|---|---|---|---|---|
| scifact | https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip | `536e14446a0ba56e…` | 5,183 | 300 | 339 | 1 |
| nfcorpus | https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/nfcorpus.zip | `efe5be03f8c5b86a…` | 3,633 | 323 | 12,334 | 1, 2 |

Test split only. A document is its title and abstract. Relevance labels are the datasets' own; queries without a positive test label are not evaluated.

## All queries, bge-small (BAAI/bge-small-en-v1.5)

| Dataset | Method | nDCG@10 | Recall@10 | Recall@100 | MRR@10 |
|---|---|---|---|---|---|
| scifact | BM25 | 0.667 | 0.794 | 0.886 | 0.635 |
| scifact | Dense (bge-small) | 0.713 | 0.836 | 0.942 | 0.682 |
| scifact | Hybrid RRF (k=60) (bge-small) | 0.706 | 0.819 | 0.968 | 0.676 |
| scifact | Weighted, alpha 0.3 (bge-small) | 0.706 | 0.833 | 0.962 | 0.672 |
| scifact | Weighted, alpha 0.5 (bge-small) | 0.729 | 0.856 | 0.968 | 0.695 |
| scifact | Weighted, alpha 0.7 (bge-small) | 0.725 | 0.848 | 0.968 | 0.693 |
| nfcorpus | BM25 | 0.314 | 0.154 | 0.237 | 0.526 |
| nfcorpus | Dense (bge-small) | 0.344 | 0.162 | 0.311 | 0.530 |
| nfcorpus | Hybrid RRF (k=60) (bge-small) | 0.345 | 0.165 | 0.307 | 0.550 |
| nfcorpus | Weighted, alpha 0.3 (bge-small) | 0.347 | 0.164 | 0.302 | 0.562 |
| nfcorpus | Weighted, alpha 0.5 (bge-small) | 0.355 | 0.167 | 0.306 | 0.560 |
| nfcorpus | Weighted, alpha 0.7 (bge-small) | 0.358 | 0.169 | 0.313 | 0.558 |

## All queries, second dense model: bge-base (BAAI/bge-base-en-v1.5)

A larger model from the same family, to see whether a stronger dense retriever leaves less for BM25 to add. BM25 is the same run as above.

| Dataset | Method | nDCG@10 | Recall@10 | Recall@100 | MRR@10 |
|---|---|---|---|---|---|
| scifact | BM25 | 0.667 | 0.794 | 0.886 | 0.635 |
| scifact | Dense (bge-base) | 0.743 | 0.874 | 0.967 | 0.708 |
| scifact | Hybrid RRF (k=60) (bge-base) | 0.722 | 0.843 | 0.969 | 0.692 |
| scifact | Weighted, alpha 0.3 (bge-base) | 0.715 | 0.837 | 0.966 | 0.681 |
| scifact | Weighted, alpha 0.5 (bge-base) | 0.744 | 0.881 | 0.966 | 0.707 |
| scifact | Weighted, alpha 0.7 (bge-base) | 0.760 | 0.893 | 0.969 | 0.725 |
| nfcorpus | BM25 | 0.314 | 0.154 | 0.237 | 0.526 |
| nfcorpus | Dense (bge-base) | 0.374 | 0.178 | 0.336 | 0.566 |
| nfcorpus | Hybrid RRF (k=60) (bge-base) | 0.356 | 0.172 | 0.328 | 0.574 |
| nfcorpus | Weighted, alpha 0.3 (bge-base) | 0.353 | 0.169 | 0.320 | 0.561 |
| nfcorpus | Weighted, alpha 0.5 (bge-base) | 0.367 | 0.175 | 0.326 | 0.575 |
| nfcorpus | Weighted, alpha 0.7 (bge-base) | 0.384 | 0.184 | 0.338 | 0.596 |

## By query group: nDCG@10, bge-small

Hybrid RRF minus dense, per query, with a paired bootstrap 95% CI (10,000 resamples, seed 2027) and an exact two-sided sign test (ties dropped).

| Dataset | Query group | Queries | BM25 | Dense | Hybrid RRF | Weighted 0.5 | RRF − dense (95% CI) | RRF wins / losses / ties | Sign test p |
|---|---|---|---|---|---|---|---|---|---|
| scifact | all | 300 | 0.667 | 0.713 | 0.706 | 0.729 | -0.007 (-0.034 to +0.019) | 47 / 46 / 207 | 1.000 |
| scifact | exact-token | 191 | 0.681 | 0.708 | 0.702 | 0.728 | -0.006 (-0.038 to +0.024) | 27 / 25 / 139 | 0.890 |
| scifact | natural-language | 109 | 0.643 | 0.720 | 0.711 | 0.731 | -0.009 (-0.057 to +0.041) | 20 / 21 / 68 | 1.000 |
| nfcorpus | all | 323 | 0.314 | 0.344 | 0.345 | 0.355 | +0.002 (-0.014 to +0.018) | 102 / 101 / 120 | 1.000 |
| nfcorpus | exact-token | 47 | 0.342 | 0.322 | 0.346 | 0.365 | +0.024 (-0.026 to +0.082) | 12 / 15 / 20 | 0.701 |
| nfcorpus | natural-language | 276 | 0.310 | 0.347 | 0.345 | 0.353 | -0.002 (-0.017 to +0.013) | 90 / 86 / 100 | 0.821 |

## By query group: nDCG@10, bge-base

| Dataset | Query group | Queries | BM25 | Dense | Hybrid RRF | Weighted 0.5 | RRF − dense (95% CI) | RRF wins / losses / ties | Sign test p |
|---|---|---|---|---|---|---|---|---|---|
| scifact | all | 300 | 0.667 | 0.743 | 0.722 | 0.744 | -0.020 (-0.048 to +0.005) | 53 / 56 / 191 | 0.848 |
| scifact | exact-token | 191 | 0.681 | 0.750 | 0.726 | 0.744 | -0.024 (-0.057 to +0.008) | 32 / 35 / 124 | 0.807 |
| scifact | natural-language | 109 | 0.643 | 0.730 | 0.715 | 0.744 | -0.015 (-0.061 to +0.030) | 21 / 21 / 67 | 1.000 |
| nfcorpus | all | 323 | 0.314 | 0.374 | 0.356 | 0.367 | -0.018 (-0.033 to -0.004) | 93 / 116 / 114 | 0.128 |
| nfcorpus | exact-token | 47 | 0.342 | 0.383 | 0.362 | 0.388 | -0.021 (-0.060 to +0.013) | 14 / 14 / 19 | 1.000 |
| nfcorpus | natural-language | 276 | 0.310 | 0.373 | 0.355 | 0.363 | -0.018 (-0.034 to -0.002) | 79 / 102 / 95 | 0.102 |

## By query group: Recall@100, bge-small

Recall@100 is what a reranker or an LLM downstream gets to work with.

| Dataset | Query group | BM25 | Dense | Hybrid RRF | Weighted 0.5 | RRF − dense (95% CI) | RRF wins / losses / ties | Sign test p |
|---|---|---|---|---|---|---|---|---|
| scifact | all | 0.886 | 0.942 | 0.968 | 0.968 | +0.027 (+0.007 to +0.050) | 9 / 1 / 290 | 0.021 |
| scifact | exact-token | 0.900 | 0.942 | 0.979 | 0.979 | +0.037 (+0.010 to +0.068) | 7 / 0 / 184 | 0.016 |
| scifact | natural-language | 0.861 | 0.940 | 0.950 | 0.950 | +0.009 (-0.018 to +0.037) | 2 / 1 / 106 | 1.000 |
| nfcorpus | all | 0.237 | 0.311 | 0.307 | 0.306 | -0.004 (-0.018 to +0.010) | 82 / 85 / 156 | 0.877 |
| nfcorpus | exact-token | 0.243 | 0.276 | 0.297 | 0.301 | +0.021 (-0.013 to +0.058) | 16 / 7 / 24 | 0.093 |
| nfcorpus | natural-language | 0.237 | 0.317 | 0.309 | 0.307 | -0.008 (-0.024 to +0.007) | 66 / 78 / 132 | 0.359 |

## By query group: Recall@100, bge-base

| Dataset | Query group | BM25 | Dense | Hybrid RRF | Weighted 0.5 | RRF − dense (95% CI) | RRF wins / losses / ties | Sign test p |
|---|---|---|---|---|---|---|---|---|
| scifact | all | 0.886 | 0.967 | 0.969 | 0.966 | +0.003 (-0.014 to +0.020) | 4 / 4 / 292 | 1.000 |
| scifact | exact-token | 0.900 | 0.974 | 0.978 | 0.978 | +0.004 (-0.013 to +0.024) | 2 / 2 / 187 | 1.000 |
| scifact | natural-language | 0.861 | 0.954 | 0.954 | 0.945 | +0.000 (-0.037 to +0.037) | 2 / 2 / 105 | 1.000 |
| nfcorpus | all | 0.237 | 0.336 | 0.328 | 0.326 | -0.009 (-0.021 to +0.003) | 66 / 100 / 157 | 0.010 |
| nfcorpus | exact-token | 0.243 | 0.343 | 0.329 | 0.346 | -0.014 (-0.052 to +0.024) | 9 / 14 / 24 | 0.405 |
| nfcorpus | natural-language | 0.237 | 0.335 | 0.328 | 0.322 | -0.008 (-0.020 to +0.005) | 57 / 86 / 133 | 0.019 |

## BM25 alone against dense alone (bge-small), by query group

| Dataset | Query group | Queries | BM25 − dense, nDCG@10 (95% CI) | BM25 wins / losses / ties | Sign test p |
|---|---|---|---|---|---|
| scifact | all | 300 | -0.045 (-0.082 to -0.009) | 53 / 83 / 164 | 0.013 |
| scifact | exact-token | 191 | -0.027 (-0.073 to +0.019) | 36 / 49 / 106 | 0.193 |
| scifact | natural-language | 109 | -0.077 (-0.137 to -0.017) | 17 / 34 / 58 | 0.024 |
| nfcorpus | all | 323 | -0.029 (-0.051 to -0.008) | 94 / 120 / 109 | 0.087 |
| nfcorpus | exact-token | 47 | +0.020 (-0.050 to +0.095) | 13 / 15 / 19 | 0.851 |
| nfcorpus | natural-language | 276 | -0.038 (-0.060 to -0.016) | 81 / 105 / 90 | 0.091 |

## Per-query wins and losses against dense (bge-small), nDCG@10, all queries

| Dataset | Method | Wins | Losses | Ties | Mean diff (95% CI) | Sign test p |
|---|---|---|---|---|---|---|
| scifact | BM25 | 53 | 83 | 164 | -0.045 (-0.082 to -0.009) | 0.013 |
| scifact | Hybrid RRF (k=60) (bge-small) | 47 | 46 | 207 | -0.007 (-0.034 to +0.019) | 1.000 |
| scifact | Weighted, alpha 0.3 (bge-small) | 55 | 62 | 183 | -0.006 (-0.036 to +0.023) | 0.579 |
| scifact | Weighted, alpha 0.5 (bge-small) | 52 | 42 | 206 | +0.017 (-0.008 to +0.041) | 0.353 |
| scifact | Weighted, alpha 0.7 (bge-small) | 41 | 28 | 231 | +0.013 (-0.001 to +0.027) | 0.148 |
| nfcorpus | BM25 | 94 | 120 | 109 | -0.029 (-0.051 to -0.008) | 0.087 |
| nfcorpus | Hybrid RRF (k=60) (bge-small) | 102 | 101 | 120 | +0.002 (-0.014 to +0.018) | 1.000 |
| nfcorpus | Weighted, alpha 0.3 (bge-small) | 99 | 103 | 121 | +0.004 (-0.014 to +0.021) | 0.833 |
| nfcorpus | Weighted, alpha 0.5 (bge-small) | 98 | 100 | 125 | +0.011 (-0.004 to +0.025) | 0.943 |
| nfcorpus | Weighted, alpha 0.7 (bge-small) | 99 | 72 | 152 | +0.014 (+0.006 to +0.023) | 0.046 |

## Per-query wins and losses against dense (bge-base), nDCG@10, all queries

| Dataset | Method | Wins | Losses | Ties | Mean diff (95% CI) | Sign test p |
|---|---|---|---|---|---|---|
| scifact | BM25 | 45 | 96 | 159 | -0.075 (-0.112 to -0.040) | < 0.001 |
| scifact | Hybrid RRF (k=60) (bge-base) | 53 | 56 | 191 | -0.020 (-0.048 to +0.005) | 0.848 |
| scifact | Weighted, alpha 0.3 (bge-base) | 53 | 72 | 175 | -0.028 (-0.059 to +0.003) | 0.107 |
| scifact | Weighted, alpha 0.5 (bge-base) | 53 | 54 | 193 | +0.002 (-0.021 to +0.024) | 1.000 |
| scifact | Weighted, alpha 0.7 (bge-base) | 46 | 35 | 219 | +0.017 (+0.002 to +0.032) | 0.266 |
| nfcorpus | BM25 | 81 | 136 | 106 | -0.060 (-0.081 to -0.040) | < 0.001 |
| nfcorpus | Hybrid RRF (k=60) (bge-base) | 93 | 116 | 114 | -0.018 (-0.033 to -0.004) | 0.128 |
| nfcorpus | Weighted, alpha 0.3 (bge-base) | 89 | 112 | 122 | -0.021 (-0.038 to -0.005) | 0.121 |
| nfcorpus | Weighted, alpha 0.5 (bge-base) | 87 | 104 | 132 | -0.007 (-0.022 to +0.006) | 0.247 |
| nfcorpus | Weighted, alpha 0.7 (bge-base) | 88 | 81 | 154 | +0.010 (+0.003 to +0.017) | 0.645 |

## The query-group rule

A query is **exact-token** if any BM25 token contains a digit, any word as written has two or more capital letters, or any token is *rare*: present in the corpus with an IDF at or above the 98th percentile of IDF over all token occurrences in the corpus. Everything else is **natural language**. The rule reads only the query and the corpus, never the labels or any retriever's output ([`groups.py`](src/hybrid_retrieval/groups.py)).

| Dataset | Rare = document frequency ≤ | Exact-token | Natural language | has digit | has acronym | has rare token |
|---|---|---|---|---|---|---|
| scifact | 1 | 191 | 109 | 114 | 142 | 69 |
| nfcorpus | 1 | 47 | 276 | 6 | 14 | 28 |

First test queries in each group, scifact:

- exact-token: “0-dimensional biomaterials show inductive properties.”; “1,000 genomes project enables mapping of genetic sequence variation consisting of rare variants with larger penetrance effects than common variants.”; “1/2000 in UK have abnormal PrP positivity.”
- natural language: “Activator-inhibitor pairs are provided dorsally by Admpchordin.”; “All hematopoietic stem cells segregate their chromosomes randomly.”; “Angiotensin converting enzyme inhibitors are associated with increased risk for functional renal insufficiency.”

First test queries in each group, nfcorpus:

- exact-token: “DHA”; “Dr. Walter Willett”; “ECMO”
- natural language: “deafness”; “Stopping Heart Disease in Childhood”; “dietary scoring”

## Timings

| Dataset | Model | Doc embedding (s) | Query embedding (s) | Exact search (s) | BM25 index (s) | BM25 search (s) |
|---|---|---|---|---|---|---|
| scifact | bge-small | 723.9 (cached) | 2.46 | 0.13 | 0.6 | 2.2 |
| scifact | bge-base | 1865.3 (cached) | 8.34 | 0.14 | 0.6 | 2.2 |
| nfcorpus | bge-small | 543.5 (cached) | 1.17 | 0.11 | 0.5 | 0.5 |
| nfcorpus | bge-base | 1204.6 (cached) | 3.45 | 0.13 | 0.5 | 0.5 |

Embedding times are from the run that filled the cache; a cached rerun skips them.
