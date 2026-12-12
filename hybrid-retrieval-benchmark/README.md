# Keywords Still Matter: Hybrid vs Vector-Only Retrieval, Measured

> Code and raw results for **[Keywords Still Matter](https://iambishal.com/ai-lab/projects/hybrid-retrieval-benchmark)** in the AI Lab on iambishal.com.
> Read the page first; this folder is its runnable companion.

| | |
|---|---|
| Type | AI Lab experiment |
| Tested with | Python 3.12 · fastembed 0.9 (BAAI/bge-small-en-v1.5, BAAI/bge-base-en-v1.5) · rank-bm25 0.2 · onnxruntime 1.32 · numpy 2.5 · last verified 2026-12-11 |
| Run | `uv run python -m hybrid_retrieval` (offline after the first download, free) |
| Tests | `uv run pytest` (offline, no downloads) |
| Keys | none |

## The question

Does adding keyword search (BM25) to dense vector search improve retrieval, and for which kinds of queries? The usual advice is "always go hybrid, keywords catch the identifiers embeddings miss". This experiment checks that on two public benchmarks with their own relevance labels, and splits the queries into those that carry a rare or exact token (gene names, numbers, acronyms) and those that are plain natural language.

## The setup

- **Data** ([`data.py`](src/hybrid_retrieval/data.py)): two BEIR datasets, test split, downloaded from the official BEIR zips on the first run and cached in `cache/` (gitignored, not committed).
  - **SciFact**: 5,183 abstracts, 300 test claims, 339 positive judgements.
  - **NFCorpus**: 3,633 medical abstracts, 323 test queries, 12,334 graded judgements (1 or 2).

  The source URLs, the zips' SHA-256 and every count are written to `results/results.json`. No relevance label is invented or edited.
- **Query groups** ([`groups.py`](src/hybrid_retrieval/groups.py)): a query is **exact-token** if a token contains a digit, a word has two or more capitals as written (DNA, PrP), or a token is rare in the corpus (IDF at or above the 98th percentile of all token occurrences). Everything else is **natural language**. The rule reads only the query text and the corpus.
- **Retrievers** ([`retrieval.py`](src/hybrid_retrieval/retrieval.py), [`fusion.py`](src/hybrid_retrieval/fusion.py)):

  | Method | What it is |
  |---|---|
  | BM25 | rank-bm25 `BM25Okapi`, defaults (k1 1.5, b 0.75); lower-case alphanumeric tokens, fixed English stopword list, no stemming ([`text.py`](src/hybrid_retrieval/text.py)) |
  | Dense | fastembed, local CPU; cosine, **exact** search over every document (no ANN, so no approximate-search error); BGE query instruction on queries |
  | Hybrid RRF | reciprocal-rank fusion of the top 100 from each, k = 60 |
  | Weighted | min-max normalise each top 100, then alpha × dense + (1 − alpha) × BM25, alpha 0.3 / 0.5 / 0.7 |

  The main dense model is `BAAI/bge-small-en-v1.5`; `BAAI/bge-base-en-v1.5` is a second, larger model from the same family.
- **Metrics** ([`metrics.py`](src/hybrid_retrieval/metrics.py), [`stats.py`](src/hybrid_retrieval/stats.py)): nDCG@10 (graded, linear gain), recall@10, recall@100, MRR@10, per dataset and per query group; per-query wins and losses against dense; a paired bootstrap 95% CI (10,000 resamples, seed 2027) and an exact sign test for each method against dense.

## Run it

```bash
uv sync
uv run pytest                                      # 14 offline tests: tokenizer, fusion, metrics, groups, stats
uv run python -m hybrid_retrieval                  # both datasets, both models
uv run python -m hybrid_retrieval --models bge-small   # main model only (about half the time)
uv run python -m hybrid_retrieval --report-only    # rebuild RESULTS.md from results/results.json
```

The first run downloads about 5 MB of data and the two ONNX models, then embeds every document on the CPU; on a 6-core desktop (Ryzen 5 3600X) that took about 21 minutes for bge-small and about 51 minutes for bge-base. Document embeddings are cached in `cache/embeddings/`, so a rerun takes under a minute (23 s here). Everything is deterministic: a rerun gives the same numbers.

Output: [`results/results.json`](results/results.json) (every number, the settings, versions, sources, timings and hardware), [`results/per_query.csv`](results/per_query.csv) (each query's scores under each method) and [`RESULTS.md`](RESULTS.md), which is generated from the JSON.

## Learning the code

Read `src/hybrid_retrieval/` in this order: `data.py` → `text.py` → `retrieval.py` → `fusion.py` → `metrics.py` → `groups.py` → `stats.py` → `run.py` → `report.py`. Then change something:

- **Stem the tokens** in `text.py` and see whether BM25, and the hybrid, move.
- **Change the fusion depth** (`DEPTH` in `fusion.py`) or RRF's k.
- **Swap the embedder**: add a fastembed model to `MODELS` in `retrieval.py`.

## Results

**Hybrid was not a free win.** Plain RRF fusion never beat dense alone on nDCG@10: with bge-small it was 0.706 vs 0.713 on SciFact and 0.345 vs 0.344 on NFCorpus, and with the stronger bge-base it was lower than dense on both (0.722 vs 0.743, 0.356 vs 0.374). Where BM25 did help was recall@100 on queries with exact tokens (digits, acronyms, rare words), with the small model: on SciFact, RRF raised bge-small's recall@100 on those queries from 0.942 to 0.979 (7 queries gained, none lost), while natural-language queries barely moved. That gain disappeared with bge-base. A dense-heavy weighted fusion (alpha 0.7) edged dense by 0.010 to 0.017 nDCG@10, but alpha was picked from three values on the same test queries. Every number, interval and caveat is in [RESULTS.md](RESULTS.md), generated from [`results/results.json`](results/results.json).

## Licence

[MIT](../LICENSE). SciFact and NFCorpus are distributed through BEIR under their own licences (see the BEIR repository); they are downloaded at run time and not redistributed here.
