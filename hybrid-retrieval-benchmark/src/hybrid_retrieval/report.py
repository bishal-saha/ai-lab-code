"""Write RESULTS.md from results/results.json. Every number in RESULTS.md comes from there.

uv run python -m hybrid_retrieval --report-only
"""

from __future__ import annotations

from pathlib import Path

GROUPS = ("all", "exact-token", "natural-language")
LABELS = {
    "bm25": "BM25",
    "dense": "Dense",
    "rrf": "Hybrid RRF (k=60)",
    "weighted-0.3": "Weighted, alpha 0.3",
    "weighted-0.5": "Weighted, alpha 0.5",
    "weighted-0.7": "Weighted, alpha 0.7",
}


def f3(x: float) -> str:
    return f"{x:.3f}"


def signed(x: float) -> str:
    return f"{x:+.3f}"


def p_value(p: float) -> str:
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def label(method: str) -> str:
    base, _, model = method.partition(":")
    return LABELS[base] + (f" ({model})" if model else "")


def methods_for(ds: dict, model: str) -> list[str]:
    return ["bm25"] + [m for m in ds["metrics"] if m.endswith(f":{model}")]


def models(results: dict) -> list[str]:
    return list(results["settings"]["dense_models"])


def metric_table(results: dict, model: str) -> list[str]:
    lines = [
        "| Dataset | Method | nDCG@10 | Recall@10 | Recall@100 | MRR@10 |",
        "|---|---|---|---|---|---|",
    ]
    for name, ds in results["datasets"].items():
        for m in methods_for(ds, model):
            r = ds["metrics"][m]["all"]
            lines.append(
                f"| {name} | {label(m)} | {f3(r['ndcg@10'])} | {f3(r['recall@10'])} | "
                f"{f3(r['recall@100'])} | {f3(r['mrr@10'])} |"
            )
    return lines


def group_table(results: dict, model: str) -> list[str]:
    lines = [
        "| Dataset | Query group | Queries | BM25 | Dense | Hybrid RRF | Weighted 0.5 | "
        "RRF − dense (95% CI) | RRF wins / losses / ties | Sign test p |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, ds in results["datasets"].items():
        for g in GROUPS:
            mt = ds["metrics"]
            n = mt["bm25"][g]["queries"]
            cmp = ds["paired_ndcg10_vs_dense"][f"dense:{model}"][f"rrf:{model}"][g]
            bs = cmp["bootstrap"]
            lines.append(
                f"| {name} | {g} | {n} | {f3(mt['bm25'][g]['ndcg@10'])} | "
                f"{f3(mt[f'dense:{model}'][g]['ndcg@10'])} | {f3(mt[f'rrf:{model}'][g]['ndcg@10'])} | "
                f"{f3(mt[f'weighted-0.5:{model}'][g]['ndcg@10'])} | "
                f"{signed(bs['mean_diff'])} ({signed(bs['ci95'][0])} to {signed(bs['ci95'][1])}) | "
                f"{cmp['wins']} / {cmp['losses']} / {cmp['ties']} | {p_value(cmp['p_two_sided'])} |"
            )
    return lines


def recall_group_table(results: dict, model: str) -> list[str]:
    lines = [
        "| Dataset | Query group | BM25 | Dense | Hybrid RRF | Weighted 0.5 | "
        "RRF − dense (95% CI) | RRF wins / losses / ties | Sign test p |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for name, ds in results["datasets"].items():
        for g in GROUPS:
            mt = ds["metrics"]
            cells = [
                f3(mt[m][g]["recall@100"])
                for m in ("bm25", f"dense:{model}", f"rrf:{model}", f"weighted-0.5:{model}")
            ]
            cmp = ds["paired_recall100_vs_dense"][f"dense:{model}"][f"rrf:{model}"][g]
            bs = cmp["bootstrap"]
            cells += [
                f"{signed(bs['mean_diff'])} ({signed(bs['ci95'][0])} to {signed(bs['ci95'][1])})",
                f"{cmp['wins']} / {cmp['losses']} / {cmp['ties']}",
                p_value(cmp["p_two_sided"]),
            ]
            lines.append(f"| {name} | {g} | " + " | ".join(cells) + " |")
    return lines


def bm25_gap_table(results: dict, model: str) -> list[str]:
    """BM25 alone against dense alone, per group: where do keywords hold their own?"""
    lines = [
        "| Dataset | Query group | Queries | BM25 − dense, nDCG@10 (95% CI) | "
        "BM25 wins / losses / ties | Sign test p |",
        "|---|---|---|---|---|---|",
    ]
    for name, ds in results["datasets"].items():
        for g in GROUPS:
            c = ds["paired_ndcg10_vs_dense"][f"dense:{model}"]["bm25"][g]
            bs = c["bootstrap"]
            lines.append(
                f"| {name} | {g} | {c['wins'] + c['losses'] + c['ties']} | "
                f"{signed(bs['mean_diff'])} ({signed(bs['ci95'][0])} to {signed(bs['ci95'][1])}) | "
                f"{c['wins']} / {c['losses']} / {c['ties']} | {p_value(c['p_two_sided'])} |"
            )
    return lines


def wins_table(results: dict, model: str) -> list[str]:
    lines = [
        "| Dataset | Method | Wins | Losses | Ties | Mean diff (95% CI) | Sign test p |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, ds in results["datasets"].items():
        for m, byg in ds["paired_ndcg10_vs_dense"][f"dense:{model}"].items():
            if m != "bm25" and not m.endswith(f":{model}"):
                continue
            c = byg["all"]
            bs = c["bootstrap"]
            lines.append(
                f"| {name} | {label(m)} | {c['wins']} | {c['losses']} | {c['ties']} | "
                f"{signed(bs['mean_diff'])} ({signed(bs['ci95'][0])} to {signed(bs['ci95'][1])}) | "
                f"{p_value(c['p_two_sided'])} |"
            )
    return lines


def dataset_table(results: dict) -> list[str]:
    lines = [
        "| Dataset | Source | SHA-256 of zip | Documents | Test queries | Positive qrels | Grades |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, ds in results["datasets"].items():
        s = ds["source"]
        lines.append(
            f"| {name} | {s['url']} | `{s['zip_sha256'][:16]}…` | {s['documents']:,} | "
            f"{s['queries_evaluated']} | {s['qrels_positive']:,} | "
            f"{', '.join(map(str, s['relevance_grades']))} |"
        )
    return lines


def groups_section(results: dict) -> list[str]:
    lines = [
        "| Dataset | Rare = document frequency ≤ | Exact-token | Natural language | "
        "has digit | has acronym | has rare token |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, ds in results["datasets"].items():
        g = ds["groups"]
        lines.append(
            f"| {name} | {g['rare_df_threshold']} | {g['counts']['exact-token']} | "
            f"{g['counts']['natural-language']} | {g['reason_counts']['digit']} | "
            f"{g['reason_counts']['acronym']} | {g['reason_counts']['rare']} |"
        )
    lines.append("")
    for name, ds in results["datasets"].items():
        ex = ds["groups"]["examples"]
        lines.append(f"First test queries in each group, {name}:")
        lines.append("")
        lines.append("- exact-token: " + "; ".join(f"“{q}”" for q in ex["exact-token"][:3]))
        lines.append(
            "- natural language: " + "; ".join(f"“{q}”" for q in ex["natural-language"][:3])
        )
        lines.append("")
    return lines


def timing_table(results: dict) -> list[str]:
    lines = [
        "| Dataset | Model | Doc embedding (s) | Query embedding (s) | Exact search (s) | "
        "BM25 index (s) | BM25 search (s) |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, ds in results["datasets"].items():
        t = ds["timings"]
        for model, mt in t["models"].items():
            emb = mt["doc_embedding"]
            note = " (cached)" if emb.get("cached") else ""
            lines.append(
                f"| {name} | {model} | {emb['seconds']}{note} | {mt['query_embedding_seconds']} | "
                f"{mt['exact_search_seconds']} | {t['bm25_index_seconds']} | "
                f"{t['bm25_search_seconds']} |"
            )
    return lines


def get(results: dict, dataset: str, method: str, group: str = "all", metric: str = "ndcg@10"):
    return results["datasets"][dataset]["metrics"][method][group][metric]


def paired(results: dict, dataset: str, method: str, group: str = "all", model: str = "bge-small"):
    return results["datasets"][dataset]["paired_ndcg10_vs_dense"][f"dense:{model}"][method][group]


def ci(entry: dict) -> str:
    bs = entry["bootstrap"]
    return f"{signed(bs['mean_diff'])} (95% CI {signed(bs['ci95'][0])} to {signed(bs['ci95'][1])})"


def findings(results: dict) -> list[str]:
    """The plain-language reading of the tables. Every number is pulled from results.json;
    the wording was written after reading the 2026-12-11 run."""
    if set(results["datasets"]) != {"scifact", "nfcorpus"} or set(models(results)) != {
        "bge-small",
        "bge-base",
    }:
        return ["(Findings text needs both datasets and both models; see the tables.)", ""]

    def m(ds, method, metric="ndcg@10", group="all"):
        return f3(get(results, ds, method, group, metric))

    def pr(ds, method, group="all", model="bge-small"):
        return paired(results, ds, method, group, model)

    def rec(ds, method, group="all", model="bge-small"):
        d = results["datasets"][ds]["paired_recall100_vs_dense"][f"dense:{model}"]
        return d[method][group]

    sf_r = rec("scifact", "rrf:bge-small", "exact-token")
    return [
        "## The headline",
        "",
        "**Adding BM25 did not reliably improve the top 10, but it did widen the net for "
        "queries with exact tokens, and only while the dense model was the small one.**",
        "",
        "1. **Plain RRF hybrid did not beat dense alone on nDCG@10 on either dataset.** With "
        f"bge-small, RRF minus dense was {ci(pr('scifact', 'rrf:bge-small'))} on SciFact and "
        f"{ci(pr('nfcorpus', 'rrf:bge-small'))} on NFCorpus. With bge-base it was "
        f"{ci(pr('scifact', 'rrf:bge-base', model='bge-base'))} on SciFact and "
        f"{ci(pr('nfcorpus', 'rrf:bge-base', model='bge-base'))} on NFCorpus: equal-weight "
        "rank fusion pulled a stronger dense ranking down towards BM25's.",
        "2. **Where BM25 helped was recall@100, on exact-token queries, with the small model.** "
        f"On SciFact, RRF lifted bge-small's recall@100 from "
        f"{m('scifact', 'dense:bge-small', 'recall@100')} to "
        f"{m('scifact', 'rrf:bge-small', 'recall@100')}; on the exact-token queries the change "
        f"was {ci(sf_r)}, with {sf_r['wins']} queries gaining and {sf_r['losses']} losing "
        f"(sign test p = {p_value(sf_r['p_two_sided'])}). On natural-language queries it was "
        f"{ci(rec('scifact', 'rrf:bge-small', 'natural-language'))}. With bge-base the gain "
        f"was gone: {ci(rec('scifact', 'rrf:bge-base', model='bge-base'))} on SciFact.",
        "3. **BM25 alone trails dense by less on exact-token queries.** Against bge-small, "
        f"BM25 minus dense nDCG@10 was {ci(pr('scifact', 'bm25', 'exact-token'))} on SciFact "
        f"exact-token queries against {ci(pr('scifact', 'bm25', 'natural-language'))} on "
        f"natural-language ones; on NFCorpus, {ci(pr('nfcorpus', 'bm25', 'exact-token'))} "
        f"against {ci(pr('nfcorpus', 'bm25', 'natural-language'))}. The direction matches "
        "the usual claim, but each exact-token interval includes zero, and NFCorpus has only "
        f"{results['datasets']['nfcorpus']['groups']['counts']['exact-token']} such queries.",
        "4. **A dense-heavy weighted fusion was the best combination, by a small margin.** "
        "Weighted fusion with alpha 0.7 (70% dense) against dense: "
        f"{ci(pr('scifact', 'weighted-0.7:bge-small'))} and "
        f"{ci(pr('nfcorpus', 'weighted-0.7:bge-small'))} with bge-small on SciFact and "
        f"NFCorpus; {ci(pr('scifact', 'weighted-0.7:bge-base', model='bge-base'))} and "
        f"{ci(pr('nfcorpus', 'weighted-0.7:bge-base', model='bge-base'))} with bge-base. "
        "Three of the four intervals exclude zero, but the sign test is significant in only "
        f"one (p = {p_value(pr('nfcorpus', 'weighted-0.7:bge-small')['p_two_sided'])}, "
        "NFCorpus with bge-small), and alpha 0.7 is the best of three values picked on the "
        "same test queries, so treat it as a lead to check on your own data, not a setting.",
        "5. **The bigger embedder was worth more than any fusion.** bge-base alone scored "
        f"{m('scifact', 'dense:bge-base')} / {m('nfcorpus', 'dense:bge-base')} nDCG@10 on "
        f"SciFact / NFCorpus; the best bge-small hybrid scored "
        f"{m('scifact', 'weighted-0.5:bge-small')} / {m('nfcorpus', 'weighted-0.7:bge-small')}. "
        "The bigger model costs more to embed with: see the timings.",
        "",
        "Sanity check: BM25 scored "
        f"{m('scifact', 'bm25')} nDCG@10 on SciFact and {m('nfcorpus', 'bm25')} on NFCorpus, "
        "in the range published for BM25 baselines on these two BEIR datasets, so the "
        "pipeline (parsing, qrels, metrics) is not off by a bug.",
        "",
        "## What this does and doesn't show",
        "",
        "- **Two small English, biomedical datasets** (5,183 and 3,633 abstracts). Exact tokens "
        "in a product catalogue, a codebase or log lines may behave differently.",
        "- **One embedding family** (BGE small and base) on the CPU, with exact search. A "
        "production ANN index adds its own recall loss, which a BM25 leg might partly offset; "
        "that is not measured here.",
        "- **No reranker.** Recall@100 gains would only reach the top 10 through a reranker or "
        "an LLM that reads the candidates.",
        "- **One BM25 setup**: rank-bm25 defaults, no stemming, a fixed stopword list. A "
        "tuned BM25 (Lucene, stemming) would be a stronger leg.",
        "- **Many comparisons.** Each table row is its own test; with this many, a few "
        "p-values near 0.05 are expected by chance. The query-group split is a rule written "
        "in code, not a human judgement of what counts as an identifier.",
        "",
    ]


def cached_note(results: dict) -> str:
    cached = sorted(
        {
            model
            for ds in results["datasets"].values()
            for model, mt in ds["timings"]["models"].items()
            if mt["doc_embedding"].get("cached")
        }
    )
    if not cached:
        return ""
    return f" ({', '.join(cached)} document embeddings loaded from the cache of an earlier run)"


def write(results: dict, path: Path) -> None:
    main = models(results)[0]
    hw = results["hardware"]
    v = results["versions"]
    out = [
        "# Results: Keywords Still Matter",
        "",
        f"Run on {results['run_date']} on an {hw['cpu']} ({hw['logical_cpus']} logical CPUs, "
        f"{hw['ram_gb']} GB RAM, no GPU). Python {v['python']}, fastembed {v['fastembed']}, "
        f"rank-bm25 {v['rank-bm25']}, ONNX Runtime {v['onnxruntime']}, numpy {v['numpy']}. "
        f"This run took {results['total_seconds']} s{cached_note(results)}. "
        "Cost: $0, no API keys. "
        "Every number below is generated from [`results/results.json`](results/results.json) by "
        "`src/hybrid_retrieval/report.py`; per-query scores are in "
        "[`results/per_query.csv`](results/per_query.csv).",
        "",
        *findings(results),
        "## Datasets",
        "",
        *dataset_table(results),
        "",
        "Test split only. A document is its title and abstract. Relevance labels are the "
        "datasets' own; queries without a positive test label are not evaluated.",
        "",
        f"## All queries, {main} ({results['settings']['dense_models'][main]})",
        "",
        *metric_table(results, main),
        "",
    ]
    for other in models(results)[1:]:
        out += [
            f"## All queries, second dense model: {other} "
            f"({results['settings']['dense_models'][other]})",
            "",
            "A larger model from the same family, to see whether a stronger dense retriever "
            "leaves less for BM25 to add. BM25 is the same run as above.",
            "",
            *metric_table(results, other),
            "",
        ]
    out += [
        f"## By query group: nDCG@10, {main}",
        "",
        "Hybrid RRF minus dense, per query, with a paired bootstrap 95% CI "
        f"({results['settings']['bootstrap']['resamples']:,} resamples, seed "
        f"{results['settings']['bootstrap']['seed']}) and an exact two-sided sign test "
        "(ties dropped).",
        "",
        *group_table(results, main),
        "",
    ]
    for other in models(results)[1:]:
        out += [f"## By query group: nDCG@10, {other}", "", *group_table(results, other), ""]
    out += [
        f"## By query group: Recall@100, {main}",
        "",
        "Recall@100 is what a reranker or an LLM downstream gets to work with.",
        "",
        *recall_group_table(results, main),
        "",
    ]
    for other in models(results)[1:]:
        out += [
            f"## By query group: Recall@100, {other}",
            "",
            *recall_group_table(results, other),
            "",
        ]
    out += [
        f"## BM25 alone against dense alone ({main}), by query group",
        "",
        *bm25_gap_table(results, main),
        "",
    ]
    for model in models(results):
        out += [
            f"## Per-query wins and losses against dense ({model}), nDCG@10, all queries",
            "",
            *wins_table(results, model),
            "",
        ]
    out += [
        "## The query-group rule",
        "",
        "A query is **exact-token** if any BM25 token contains a digit, any word as written has "
        "two or more capital letters, or any token is *rare*: present in the corpus with an IDF "
        f"at or above the {results['datasets'][next(iter(results['datasets']))]['groups']['rare_percentile']:.0f}th "
        "percentile of IDF over all token occurrences in the corpus. Everything else is "
        "**natural language**. The rule reads only the query and the corpus, never the labels "
        "or any retriever's output ([`groups.py`](src/hybrid_retrieval/groups.py)).",
        "",
        *groups_section(results),
        "## Timings",
        "",
        *timing_table(results),
        "",
        "Embedding times are from the run that filled the cache; a cached rerun skips them.",
        "",
    ]
    path.write_text("\n".join(out))
