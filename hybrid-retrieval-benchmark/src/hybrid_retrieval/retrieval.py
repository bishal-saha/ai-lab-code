"""The two base retrievers. Each returns, per query, its top `depth` docs as (index, score).

    bm25   rank-bm25's BM25Okapi with its defaults (k1 = 1.5, b = 0.75, epsilon = 0.25) over
           the tokens from `text.tokenize`.
    dense  a fastembed model run locally on the CPU. Documents and queries are embedded,
           L2-normalised, and every query is scored against every document (cosine, exact
           search, no ANN index), so no approximate-search error enters the comparison.
           BGE models get their published query instruction; documents get none.

Document embeddings are cached in `cache/embeddings/`, keyed by model, dataset and a hash of
the texts, so a rerun only embeds what changed.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from hybrid_retrieval.text import tokenize

DEPTH = 100
MODELS = {
    "bge-small": "BAAI/bge-small-en-v1.5",
    "bge-base": "BAAI/bge-base-en-v1.5",
}
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "

Ranking = list[tuple[int, float]]


def top(scores: np.ndarray, depth: int = DEPTH) -> Ranking:
    """Best `depth` indices by score; ties broken by lower index (a stable sort)."""
    order = np.argsort(-scores, kind="stable")[:depth]
    return [(int(i), float(scores[i])) for i in order]


class BM25:
    def __init__(self, doc_tokens: list[list[str]]):
        self.index = BM25Okapi(doc_tokens)

    def search(self, queries: list[str], depth: int = DEPTH) -> list[Ranking]:
        return [top(self.index.get_scores(tokenize(q)), depth) for q in queries]


def _digest(texts: list[str]) -> str:
    h = hashlib.sha256()
    for t in texts:
        h.update(t.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()[:16]


class Dense:
    def __init__(self, key: str, cache_dir: Path):
        from fastembed import TextEmbedding

        self.key = key
        self.name = MODELS[key]
        self.model = TextEmbedding(self.name)
        self.cache_dir = cache_dir / "embeddings" / key

    def _embed(self, texts: list[str]) -> np.ndarray:
        vectors = np.array(list(self.model.embed(texts, batch_size=32)), dtype=np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    def embed_docs(self, dataset: str, texts: list[str]) -> tuple[np.ndarray, dict]:
        """Embed (or load cached) document vectors; returns them and how long embedding took."""
        stem = self.cache_dir / f"{dataset}-{_digest(texts)}"
        npy, meta = stem.with_suffix(".npy"), stem.with_suffix(".json")
        if npy.exists() and meta.exists():
            info = json.loads(meta.read_text())
            return np.load(npy), {**info, "cached": True}
        start = time.perf_counter()
        vectors = self._embed(texts)
        info = {"documents": len(texts), "seconds": round(time.perf_counter() - start, 1)}
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        np.save(npy, vectors)
        meta.write_text(json.dumps(info))
        return vectors, {**info, "cached": False}

    def embed_queries(self, texts: list[str]) -> np.ndarray:
        prefix = QUERY_INSTRUCTION if self.name.startswith("BAAI/bge") else ""
        return self._embed([prefix + t for t in texts])

    @staticmethod
    def search(query_vectors: np.ndarray, doc_vectors: np.ndarray, depth: int = DEPTH):
        sims = query_vectors @ doc_vectors.T
        return [top(row, depth) for row in sims]
