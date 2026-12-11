"""Offline checks of every piece the numbers depend on. No downloads, no model."""

import math

import pytest

from hybrid_retrieval import data, fusion, metrics, stats
from hybrid_retrieval.groups import QueryGrouper, rare_df_threshold
from hybrid_retrieval.retrieval import BM25, top
from hybrid_retrieval.text import tokenize

# --- tokenizer -------------------------------------------------------------------------------


def test_tokenizer_lowercases_splits_and_drops_stopwords():
    assert tokenize("The IL-6 level in 2.5mg of TNF-alpha") == [
        "il",
        "6",
        "level",
        "2",
        "5mg",
        "tnf",
        "alpha",
    ]


def test_tokenizer_keeps_digits_and_handles_empty():
    assert tokenize("p53 BRCA1") == ["p53", "brca1"]
    assert tokenize("") == []
    assert tokenize("of the and") == []


# --- data parsing ----------------------------------------------------------------------------


def test_parse_joins_title_and_keeps_only_positive_judged_queries(tiny_zip):
    docs, queries, qrels = data.parse("tiny", tiny_zip)
    assert docs[0] == ("d1", "BRCA1 mutations BRCA1 mutations raise breast cancer risk.")
    assert [q for q, _ in queries] == ["1", "2"]  # query 3 has no qrels
    assert qrels == {"1": {"d1": 2, "d4": 1}, "2": {"d2": 1}}  # score-0 row dropped


def test_bm25_ranks_the_exact_match_first(tiny_zip):
    docs, _, _ = data.parse("tiny", tiny_zip)
    bm25 = BM25([tokenize(t) for _, t in docs])
    (ranking,) = bm25.search(["BRCA1"], depth=4)
    assert ranking[0][0] == 0
    assert len(ranking) == 4


def test_top_breaks_ties_by_index():
    import numpy as np

    assert [i for i, _ in top(np.array([0.5, 0.9, 0.5, 0.9]), 4)] == [1, 3, 0, 2]


# --- fusion ----------------------------------------------------------------------------------


def test_rrf_matches_hand_worked_scores():
    dense = [(10, 0.9), (20, 0.8), (30, 0.7)]
    bm25 = [(20, 12.0), (40, 7.0)]
    fused = dict(fusion.rrf([dense, bm25], k=60))
    assert fused[20] == pytest.approx(1 / 62 + 1 / 61)
    assert fused[10] == pytest.approx(1 / 61)
    assert fused[40] == pytest.approx(1 / 62)
    assert fused[30] == pytest.approx(1 / 63)
    assert [d for d, _ in fusion.rrf([dense, bm25], k=60)] == [20, 10, 40, 30]


def test_rrf_ignores_ranks_beyond_depth():
    long = [(i, 1.0) for i in range(5)]
    assert {d for d, _ in fusion.rrf([long], depth=2)} == {0, 1}


def test_minmax_normalisation_and_constant_list():
    assert fusion.minmax([(1, 10.0), (2, 5.0), (3, 0.0)]) == {1: 1.0, 2: 0.5, 3: 0.0}
    assert fusion.minmax([(1, 3.0), (2, 3.0)]) == {1: 1.0, 2: 1.0}
    assert fusion.minmax([]) == {}


def test_weighted_fusion_hand_worked():
    dense = [(1, 0.9), (2, 0.7), (3, 0.5)]  # -> 1.0, 0.5, 0.0
    bm25 = [(3, 20.0), (4, 10.0), (1, 0.0)]  # -> 1.0, 0.5, 0.0
    fused = dict(fusion.weighted(dense, bm25, alpha=0.3))
    assert fused[1] == pytest.approx(0.3 * 1.0 + 0.7 * 0.0)
    assert fused[2] == pytest.approx(0.3 * 0.5)  # missing from bm25 -> 0
    assert fused[3] == pytest.approx(0.3 * 0.0 + 0.7 * 1.0)
    assert fused[4] == pytest.approx(0.7 * 0.5)
    assert [d for d, _ in fusion.weighted(dense, bm25, alpha=0.3)] == [3, 4, 1, 2]


# --- metrics ---------------------------------------------------------------------------------


def test_ndcg_hand_worked_graded():
    rels = {"a": 2, "b": 1}
    # ranked: x, a, b -> DCG = 2/log2(3) + 1/log2(4); ideal: a, b -> 2/log2(2) + 1/log2(3)
    expected = (2 / math.log2(3) + 1 / 2) / (2 + 1 / math.log2(3))
    assert metrics.ndcg(["x", "a", "b"], rels, 10) == pytest.approx(expected)
    assert metrics.ndcg(["a", "b"], rels, 10) == pytest.approx(1.0)
    assert metrics.ndcg(["x", "y"], rels, 10) == 0.0
    assert metrics.ndcg(["x", "a"], rels, 1) == 0.0  # cut-off respected


def test_recall_and_mrr_hand_worked():
    rels = {"a": 1, "b": 1, "c": 1, "d": 1}
    ranked = ["x", "a", "y", "b"] + [f"z{i}" for i in range(20)] + ["c"]
    assert metrics.recall(ranked, rels, 2) == pytest.approx(0.25)
    assert metrics.recall(ranked, rels, 10) == pytest.approx(0.5)
    assert metrics.recall(ranked, rels, 100) == pytest.approx(0.75)
    assert metrics.mrr(ranked, rels, 10) == pytest.approx(0.5)
    assert metrics.mrr(["x"] * 10 + ["a"], rels, 10) == 0.0


# --- query groups ----------------------------------------------------------------------------


def test_query_group_rule(tiny_zip):
    docs, _, _ = data.parse("tiny", tiny_zip)
    grouper = QueryGrouper([tokenize(t) for _, t in docs])
    assert "digit" in grouper.reasons("Does BRCA1 raise cancer risk?")
    assert "acronym" in grouper.reasons("Is DNA involved?")
    assert grouper.threshold == 1  # in four tiny docs, the rarest 2% of text is df-1 words
    assert grouper.reasons("Can diet protect the heart?") == ["rare"]  # "diet": one doc only
    assert grouper.reasons("Is cancer a heart disease risk?") == []
    assert grouper.group("Is cancer a heart disease risk?") == "natural-language"
    # a word that never appears in the corpus is not "rare": BM25 could not match it anyway
    assert grouper.reasons("unseenword everywhere") == []
    assert grouper.group("Is DNA involved?") == "exact-token"


def test_rare_threshold_by_occurrence_percentile():
    # "common" fills 97 of 100 occurrences across 4 docs; three hapaxes fill the last 3%.
    docs = [["common"] * 25 for _ in range(4)]
    docs[0] = docs[0][:22] + ["x1", "x2", "x3"]
    assert rare_df_threshold(docs, 50.0) == 4  # half the text is "common" (df 4)
    assert rare_df_threshold(docs, 98.0) == 1  # the last 2% are the df-1 hapaxes
    grouper = QueryGrouper(docs, 98.0)
    assert grouper.reasons("x1") == ["digit", "rare"]
    assert grouper.reasons("common") == []


# --- paired statistics -----------------------------------------------------------------------


def test_sign_test_and_bootstrap_are_deterministic():
    a, b = [1.0, 1.0, 1.0, 0.5, 0.2], [0.0, 0.0, 0.0, 0.5, 0.3]
    s = stats.sign_test(a, b)
    assert (s["wins"], s["losses"], s["ties"]) == (3, 1, 1)
    assert s["p_two_sided"] == pytest.approx(2 * (1 + 4) / 16)
    first, second = stats.paired_bootstrap(a, b), stats.paired_bootstrap(a, b)
    assert first == second
    assert first["mean_diff"] == pytest.approx(0.58)
    assert first["ci95"][0] <= 0.58 <= first["ci95"][1]
