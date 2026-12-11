"""Run the whole experiment: download, index, retrieve, score, compare, write results.

uv run python -m hybrid_retrieval                      # both datasets, both models
uv run python -m hybrid_retrieval --models bge-small   # the main model only (faster)
uv run python -m hybrid_retrieval --report-only        # rebuild RESULTS.md from results.json
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np

from hybrid_retrieval import data, fusion, metrics, report, stats
from hybrid_retrieval.groups import RARE_PERCENTILE, QueryGrouper
from hybrid_retrieval.retrieval import BM25, MODELS, QUERY_INSTRUCTION, Dense
from hybrid_retrieval.text import tokenize

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "cache"
RESULTS = ROOT / "results"
GROUPS = ("all", "exact-token", "natural-language")


def aggregate(per_query: list[dict], method: str, group: str) -> dict:
    rows = [r for r in per_query if group == "all" or r["group"] == group]
    out = {m: float(np.mean([r[method][m] for r in rows])) for m in metrics.METRICS}
    return {**out, "queries": len(rows)}


def hardware() -> dict:
    mem = None
    try:
        with open("/proc/meminfo") as f:
            mem = round(int(f.readline().split()[1]) / 1024 / 1024, 1)
    except OSError:
        pass
    cpu = platform.processor() or platform.machine()
    try:
        with open("/proc/cpuinfo") as f:
            cpu = next(line.split(":", 1)[1].strip() for line in f if "model name" in line)
    except (OSError, StopIteration):
        pass
    return {
        "cpu": cpu,
        "logical_cpus": os.cpu_count(),
        "ram_gb": mem,
        "os": platform.platform(),
        "gpu": "none used (ONNX Runtime CPU execution provider)",
    }


def run_dataset(name: str, models: list[Dense]) -> tuple[dict, list[dict]]:
    timings: dict = {}
    t = time.perf_counter()
    ds = data.load(name, CACHE)
    timings["load_seconds"] = round(time.perf_counter() - t, 1)
    print(f"[{name}] {len(ds.doc_ids)} docs, {len(ds.query_ids)} test queries")

    t = time.perf_counter()
    doc_tokens = [tokenize(d) for d in ds.doc_texts]
    bm25 = BM25(doc_tokens)
    grouper = QueryGrouper(doc_tokens)
    timings["bm25_index_seconds"] = round(time.perf_counter() - t, 1)

    t = time.perf_counter()
    rankings = {"bm25": bm25.search(ds.query_texts)}
    timings["bm25_search_seconds"] = round(time.perf_counter() - t, 1)

    timings["models"] = {}
    for model in models:
        mt: dict = {}
        doc_vectors, info = model.embed_docs(name, ds.doc_texts)
        mt["doc_embedding"] = info
        t = time.perf_counter()
        query_vectors = model.embed_queries(ds.query_texts)
        mt["query_embedding_seconds"] = round(time.perf_counter() - t, 2)
        t = time.perf_counter()
        dense = Dense.search(query_vectors, doc_vectors)
        mt["exact_search_seconds"] = round(time.perf_counter() - t, 2)
        t = time.perf_counter()
        rankings[f"dense:{model.key}"] = dense
        rankings[f"rrf:{model.key}"] = [
            fusion.rrf([d, b]) for d, b in zip(dense, rankings["bm25"], strict=True)
        ]
        for alpha in fusion.ALPHAS:
            rankings[f"weighted-{alpha}:{model.key}"] = [
                fusion.weighted(d, b, alpha) for d, b in zip(dense, rankings["bm25"], strict=True)
            ]
        mt["fusion_seconds"] = round(time.perf_counter() - t, 2)
        timings["models"][model.key] = mt
        print(f"[{name}] {model.key}: {mt}")

    per_query = []
    for qi, (qid, text) in enumerate(zip(ds.query_ids, ds.query_texts, strict=True)):
        rels = ds.qrels[qid]
        row = {
            "dataset": name,
            "query_id": qid,
            "query": text,
            "group": grouper.group(text),
            "reasons": grouper.reasons(text),
            "relevant": len(rels),
        }
        for method, ranks in rankings.items():
            ranked = [ds.doc_ids[i] for i, _ in ranks[qi]]
            row[method] = metrics.score(ranked, rels)
        per_query.append(row)

    methods = list(rankings)
    table = {m: {g: aggregate(per_query, m, g) for g in GROUPS} for m in methods}

    def compare(metric: str, keep) -> dict:
        """Each method against the same model's dense run, per query group, on one metric."""
        out: dict = {}
        for model in models:
            base = f"dense:{model.key}"
            for method in methods:
                if method == base or not keep(method, model.key):
                    continue
                out.setdefault(base, {})[method] = {}
                for g in GROUPS:
                    rows = [r for r in per_query if g == "all" or r["group"] == g]
                    a = [r[method][metric] for r in rows]
                    b = [r[base][metric] for r in rows]
                    entry = stats.sign_test(a, b)
                    entry["bootstrap"] = stats.paired_bootstrap(a, b)
                    out[base][method][g] = entry
        return out

    paired = compare("ndcg@10", lambda m, key: m == "bm25" or m.endswith(f":{key}"))
    paired_recall = compare(
        "recall@100", lambda m, key: m in ("bm25", f"rrf:{key}", f"weighted-0.5:{key}")
    )

    group_info = {
        "rare_df_threshold": grouper.threshold,
        "rare_percentile": RARE_PERCENTILE,
        "counts": {g: sum(1 for r in per_query if r["group"] == g) for g in GROUPS[1:]},
        "reason_counts": {
            reason: sum(1 for r in per_query if reason in r["reasons"])
            for reason in ("digit", "acronym", "rare")
        },
        "examples": {g: [r["query"] for r in per_query if r["group"] == g][:5] for g in GROUPS[1:]},
    }
    result = {
        "source": ds.source,
        "groups": group_info,
        "metrics": table,
        "paired_ndcg10_vs_dense": paired,
        "paired_recall100_vs_dense": paired_recall,
        "timings": timings,
    }
    return result, per_query


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", nargs="+", default=list(MODELS), choices=list(MODELS))
    parser.add_argument("--datasets", nargs="+", default=list(data.DATASETS))
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    if args.report_only:
        report.write(json.loads((RESULTS / "results.json").read_text()), ROOT / "RESULTS.md")
        return

    start = time.perf_counter()
    models = [Dense(key, CACHE) for key in args.models]
    out: dict = {
        "experiment": "Keywords Still Matter: Hybrid vs Vector-Only Retrieval, Measured",
        "run_date": time.strftime("%Y-%m-%d"),
        "settings": {
            "bm25": "rank_bm25.BM25Okapi defaults (k1=1.5, b=0.75, epsilon=0.25)",
            "tokenizer": "lower-case, [a-z0-9]+ runs, fixed English stopword list, no stemming",
            "dense_models": {m.key: m.name for m in models},
            "dense_search": "exact cosine over all documents (L2-normalised dot product)",
            "query_instruction": QUERY_INSTRUCTION,
            "candidate_depth": fusion.DEPTH,
            "rrf_k": fusion.RRF_K,
            "weighted_alphas_dense_weight": list(fusion.ALPHAS),
            "weighted_normalisation": "min-max within each retriever's top 100; missing = 0",
            "ndcg_gain": "linear (graded qrels), log2 discount",
            "bootstrap": {"resamples": stats.RESAMPLES, "seed": stats.SEED},
        },
        "versions": {
            "python": platform.python_version(),
            **{p: version(p) for p in ("fastembed", "rank-bm25", "numpy", "onnxruntime")},
        },
        "hardware": hardware(),
        "datasets": {},
    }
    all_rows = []
    for name in args.datasets:
        result, rows = run_dataset(name, models)
        out["datasets"][name] = result
        all_rows.extend(rows)
    out["total_seconds"] = round(time.perf_counter() - start, 1)

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "results.json").write_text(json.dumps(out, indent=2) + "\n")
    methods = [k for k in all_rows[0] if isinstance(all_rows[0][k], dict)]
    with (RESULTS / "per_query.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["dataset", "query_id", "group", "reasons", "relevant"]
            + [f"{m}|{x}" for m in methods for x in metrics.METRICS]
        )
        for r in all_rows:
            w.writerow(
                [r["dataset"], r["query_id"], r["group"], "+".join(r["reasons"]), r["relevant"]]
                + [f"{r[m][x]:.4f}" for m in methods for x in metrics.METRICS]
            )
    report.write(out, ROOT / "RESULTS.md")
    print(f"done in {out['total_seconds']}s -> results/results.json, RESULTS.md")


if __name__ == "__main__":
    main()
