"""Two ways to merge a BM25 ranking with a dense ranking.

Both take each retriever's top `depth` (100) results as (doc index, score) pairs, best first.

    rrf       reciprocal-rank fusion (Cormack et al., 2009): score(d) = sum over the lists that
              contain d of 1 / (k + rank), rank counted from 1, k = 60. Scores are ignored.
    weighted  min-max normalise each list's scores to [0, 1] within its own top `depth`, then
              score(d) = alpha * dense + (1 - alpha) * bm25. A document missing from one list
              gets 0 from it. alpha is the dense weight. If every score in a list is equal,
              that list's normalised scores are all 1.

Ties are broken by document index, so every run gives the same order.
"""

from __future__ import annotations

RRF_K = 60
DEPTH = 100
ALPHAS = (0.3, 0.5, 0.7)

Ranking = list[tuple[int, float]]  # (doc index, score), best first


def rrf(rankings: list[Ranking], k: int = RRF_K, depth: int = DEPTH) -> Ranking:
    score: dict[int, float] = {}
    for ranking in rankings:
        for rank, (doc, _) in enumerate(ranking[:depth], start=1):
            score[doc] = score.get(doc, 0.0) + 1.0 / (k + rank)
    return sorted(score.items(), key=lambda item: (-item[1], item[0]))


def minmax(ranking: Ranking) -> dict[int, float]:
    if not ranking:
        return {}
    scores = [s for _, s in ranking]
    lo, hi = min(scores), max(scores)
    if hi == lo:
        return {doc: 1.0 for doc, _ in ranking}
    return {doc: (s - lo) / (hi - lo) for doc, s in ranking}


def weighted(dense: Ranking, bm25: Ranking, alpha: float, depth: int = DEPTH) -> Ranking:
    d, b = minmax(dense[:depth]), minmax(bm25[:depth])
    fused = {doc: alpha * d.get(doc, 0.0) + (1 - alpha) * b.get(doc, 0.0) for doc in d.keys() | b}
    return sorted(fused.items(), key=lambda item: (-item[1], item[0]))
