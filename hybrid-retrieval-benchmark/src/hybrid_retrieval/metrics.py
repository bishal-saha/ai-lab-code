"""Ranking metrics for one query, written out so they can be checked by hand.

`ranked` is a list of doc ids, best first. `rels` maps doc id -> graded relevance (> 0).

    ndcg@k    DCG = sum over the top k of rel / log2(rank + 1), rank from 1 (linear gain, as in
              BEIR's pytrec_eval scoring), divided by the DCG of the ideal order of all the
              query's judged documents.
    recall@k  the share of the query's relevant documents found in the top k.
    mrr@k     1 / rank of the first relevant document in the top k, else 0.
"""

from __future__ import annotations

import math


def ndcg(ranked: list[str], rels: dict[str, int], k: int = 10) -> float:
    dcg = sum(rels.get(d, 0) / math.log2(i + 2) for i, d in enumerate(ranked[:k]))
    ideal = sorted(rels.values(), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def recall(ranked: list[str], rels: dict[str, int], k: int) -> float:
    if not rels:
        return 0.0
    return len(set(ranked[:k]) & rels.keys()) / len(rels)


def mrr(ranked: list[str], rels: dict[str, int], k: int = 10) -> float:
    for i, d in enumerate(ranked[:k]):
        if d in rels:
            return 1.0 / (i + 1)
    return 0.0


METRICS = ("ndcg@10", "recall@10", "recall@100", "mrr@10")


def score(ranked: list[str], rels: dict[str, int]) -> dict[str, float]:
    return {
        "ndcg@10": ndcg(ranked, rels, 10),
        "recall@10": recall(ranked, rels, 10),
        "recall@100": recall(ranked, rels, 100),
        "mrr@10": mrr(ranked, rels, 10),
    }
