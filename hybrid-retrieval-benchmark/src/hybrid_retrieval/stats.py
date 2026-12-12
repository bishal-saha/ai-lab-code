"""Paired comparisons of two methods over the same queries (fixed seed, so reruns match)."""

from __future__ import annotations

import math

import numpy as np

SEED = 2027
RESAMPLES = 10_000


def paired_bootstrap(a: list[float], b: list[float], seed: int = SEED, n: int = RESAMPLES) -> dict:
    """95% percentile CI for mean(a - b), resampling queries with replacement."""
    diff = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(diff), size=(n, len(diff)))
    means = diff[idx].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return {
        "mean_diff": float(diff.mean()),
        "ci95": [float(lo), float(hi)],
        "share_resamples_above_0": float((means > 0).mean()),
        "resamples": n,
        "seed": seed,
    }


def sign_test(a: list[float], b: list[float], eps: float = 1e-12) -> dict:
    """Exact two-sided sign test on the per-query differences; ties are dropped."""
    wins = sum(1 for x, y in zip(a, b, strict=True) if x - y > eps)
    losses = sum(1 for x, y in zip(a, b, strict=True) if y - x > eps)
    n = wins + losses
    k = min(wins, losses)
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2**n) if n else 1.0
    return {"wins": wins, "losses": losses, "ties": len(a) - n, "p_two_sided": p}
