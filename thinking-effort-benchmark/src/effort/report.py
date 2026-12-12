"""Build results/results.json and RESULTS.md from the raw rows. Every number comes from here.

uv run python -m effort.report
"""

from __future__ import annotations

import json
import platform
import random
import statistics
from importlib.metadata import version
from pathlib import Path
from typing import Any

from effort.grading import grade, parse_plan
from effort.models import CELLS, MAX_TOKENS
from effort.pricing import CACHE_READ_X, CACHE_WRITE_X, PRICES, SOURCES, cost_usd
from effort.run import HARD_CAP_USD, RESULTS, ROOT, SPEND
from effort.tasks import SEED, generate

BOOT_N, BOOT_SEED = 2000, 7
DIFFICULTIES = ("easy", "hard", "expert")


def bootstrap_ci(
    values: list[int] | list[list[int]], n: int = BOOT_N, seed: int = BOOT_SEED
) -> tuple[float, float]:
    """95% percentile bootstrap CI for a success rate, fixed seed. Pass a flat list of 0/1
    outcomes, or one list per task (its repeats): then whole tasks are resampled, so repeats
    of the same task are not treated as independent."""
    if not values:
        return (float("nan"), float("nan"))
    clusters = [v if isinstance(v, list) else [v] for v in values]
    rng = random.Random(seed)
    k = len(clusters)
    means = []
    for _ in range(n):
        pick = rng.choices(clusters, k=k)
        means.append(sum(map(sum, pick)) / sum(map(len, pick)))
    means.sort()
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def percentile(xs: list[float], q: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    i = (len(xs) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def cell_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    wins = [int(r["success"]) for r in rows]
    cost = sum(r["cost_usd"] for r in rows)
    per_task: dict[str, list[int]] = {}
    for r in rows:
        per_task.setdefault(r["task_id"], []).append(int(r["success"]))
    lo, hi = bootstrap_ci(list(per_task.values()))
    lat = [r["latency_s"] for r in rows]
    return {
        "n": n,
        "successes": sum(wins),
        "success_rate": sum(wins) / n,
        "ci95": [lo, hi],
        "mean_output_tokens": statistics.fmean(r["output_tokens"] for r in rows),
        "mean_input_tokens": statistics.fmean(
            r["input_tokens"] + r["cache_read"] + r["cache_write"] for r in rows
        ),
        "cost_usd": cost,
        "cost_per_task": cost / n,
        "cost_per_success": cost / sum(wins) if sum(wins) else None,
        "latency_p50_s": percentile(lat, 0.5),
        "latency_p95_s": percentile(lat, 0.95),
        "failures": {
            k: sum(1 for r in rows if r["reason"] == k)
            for k in sorted({r["reason"] for r in rows if not r["success"]})
        },
    }


def load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]


def regrade(rows: list[dict[str, Any]]) -> None:
    """Grade every row again from its stored plan text, so grading is reproducible and one
    grader version covers all rows. The grade recorded at run time is kept as success_at_run."""
    tasks = {t.id: t for t in generate()}
    for r in rows:
        r.setdefault("success_at_run", r["success"])
        if r["stop_reason"] in ("refusal", "max_tokens"):
            continue
        g = grade(tasks[r["task_id"]], parse_plan(r["plan"]))
        r.update(g)


def build() -> dict[str, Any]:
    rows = load(RESULTS / "runs.jsonl")
    pilot = load(RESULTS / "pilot-v1-whole-prompt-cache.jsonl") + load(RESULTS / "pilot.jsonl")
    regrade(rows)
    regrade(pilot)
    spend = load(SPEND)
    for r in rows + pilot:  # every recorded cost must recompute from its usage
        price_model = r["model"]
        assert (
            abs(
                cost_usd(
                    price_model,
                    r["input_tokens"],
                    r["output_tokens"],
                    r["cache_read"],
                    r["cache_write"],
                )
                - r["cost_usd"]
            )
            < 1e-9
        ), r["task_id"]
    rep1 = [r for r in rows if r.get("repeat", 1) == 1]
    cells = [c for c in CELLS if any(r["cell"] == c for r in rep1)]
    # Compare cells only on tasks every reported cell completed (a cap stop can leave gaps).
    common = (
        set.intersection(*({r["task_id"] for r in rep1 if r["cell"] == c} for c in cells))
        if cells
        else set()
    )
    table = {}
    for c in cells:
        rs = [r for r in rep1 if r["cell"] == c and r["task_id"] in common]
        table[c] = {
            "model": CELLS[c].model,
            "effort": CELLS[c].effort,
            "thinking": CELLS[c].thinking,
            "all": cell_stats(rs),
            **{d: cell_stats([r for r in rs if r["difficulty"] == d]) for d in DIFFICULTIES},
            "by_template": {
                t: cell_stats([r for r in rs if r["template"] == t])
                for t in sorted({r["template"] for r in rs})
            },
        }
    # Repeat 2: the expert tier again, Sonnet cells only, to see how much one run varies.
    rep2_cells = [c for c in CELLS if any(r["cell"] == c and r.get("repeat") == 2 for r in rows)]
    expert_repeat = {}
    for c in rep2_cells:
        r2 = [r for r in rows if r["cell"] == c and r.get("repeat") == 2]
        ids = {r["task_id"] for r in r2}
        r1 = [r for r in rep1 if r["cell"] == c and r["task_id"] in ids]
        expert_repeat[c] = {
            "repeat1": cell_stats(r1),
            "repeat2": cell_stats(r2),
            "pooled": cell_stats(r1 + r2),
            "same_outcome": sum(
                a["success"] == b["success"] for a in r1 for b in r2 if a["task_id"] == b["task_id"]
            ),
            "pairs": len(ids & {r["task_id"] for r in r1}),
        }
    failures = [
        {
            k: r.get(k, 1)
            for k in ("cell", "repeat", "task_id", "difficulty", "template", "reason", "error")
        }
        for r in sorted(rows, key=lambda r: (r.get("repeat", 1), r["task_id"], r["cell"]))
        if not r["success"]
    ]
    dates = sorted({r["ts"][:10] for r in rows + pilot})
    return {
        "experiment": "thinking-effort-benchmark",
        "question": "Does more thinking effort improve plan accuracy on tool-planning tasks, and what does it cost?",
        "note": (
            "On Claude Sonnet 5.5 and Opus 5.5 a fixed thinking budget (budget_tokens) is rejected; "
            "the cells vary output_config.effort under adaptive thinking, plus Sonnet 5.5 with "
            "thinking off (thinking.type=between_tools, at effort high)."
        ),
        "task_seed": SEED,
        "bootstrap": {"resamples": BOOT_N, "seed": BOOT_SEED, "interval": "95% percentile"},
        "max_tokens": MAX_TOKENS,
        "tasks_compared": sorted(common),
        "model_ids_returned": sorted({r["model_id"] for r in rows + pilot}),
        "prices_usd_per_mtok": {
            m: {"input": p[0], "output": p[1]} for m, p in PRICES.items() if m != "fake"
        },
        "cache_multipliers": {
            "write_5m": CACHE_WRITE_X,
            "read": {m: x for m, x in CACHE_READ_X.items() if m != "fake"},
        },
        "price_sources": SOURCES,
        "prices_verified": "2026-12-11",
        "sdk": {"anthropic": version("anthropic"), "python": platform.python_version()},
        "run_dates": dates,
        "spend": {
            "cap_usd": HARD_CAP_USD,
            "total_usd": round(sum(s["cost_usd"] for s in spend), 6),
            "pilot_usd": round(sum(s["cost_usd"] for s in spend if s.get("phase") == "pilot"), 6),
            "main_usd": round(sum(s["cost_usd"] for s in spend if s.get("phase") == "main"), 6),
            "repeat2_usd": round(sum(s["cost_usd"] for s in spend if s.get("repeat") == 2), 6),
            "calls": len(spend),
        },
        "cells": table,
        "expert_repeat": expert_repeat,
        "failures": failures,
        "pilot_rows": pilot,
        "rows": rows,
    }


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def _row(name: str, s: dict[str, Any]) -> str:
    if not s.get("n"):
        return f"| {name} | 0 | | | | | | | |"
    cps = f"${s['cost_per_success']:.4f}" if s["cost_per_success"] else "n/a"
    return (
        f"| {name} | {s['n']} | {_pct(s['success_rate'])} ({_pct(s['ci95'][0])}–{_pct(s['ci95'][1])}) "
        f"| {s['mean_output_tokens']:.0f} | ${s['cost_per_task']:.4f} | {cps} "
        f"| {s['latency_p50_s']:.1f} s | {s['latency_p95_s']:.1f} s |"
    )


HEAD = (
    "| Cell | n | Plan success (95% CI) | Mean output tokens (incl. thinking) | Cost / task "
    "| Cost / successful task | p50 latency | p95 latency |\n|---|---|---|---|---|---|---|---|"
)


def markdown(res: dict[str, Any]) -> str:
    cells = res["cells"]
    sp = res["spend"]
    out = [
        "# Results: Think Harder? Thinking effort vs accuracy on tool-planning tasks",
        "",
        "Generated by `uv run python -m effort.report` from `results/results.json`. Do not edit by hand.",
        "",
        f"- Run dates: {', '.join(res['run_dates'])}. Models: {', '.join(res['model_ids_returned'])}. "
        f"anthropic SDK {res['sdk']['anthropic']}, Python {res['sdk']['python']}.",
        f"- Tasks compared: {len(res['tasks_compared'])} (seed {res['task_seed']}), the same tasks in every cell, one run each; the expert tier was run a second time on the Sonnet cells (last section).",
        f"- Spend: **${sp['total_usd']:.4f}** in {sp['calls']} billed calls (pilots ${sp['pilot_usd']:.4f}, grid ${sp['main_usd'] - sp['repeat2_usd']:.4f}, expert repeat ${sp['repeat2_usd']:.4f}); cap ${sp['cap_usd']:.2f}.",
        '- Effort is not a token budget: it is a hint the model applies adaptively. "off" is Sonnet 5.5 with `thinking: {type: "between_tools"}` at effort `high`.',
        "",
        "## All tasks",
        "",
        HEAD,
    ]
    out += [_row(c, v["all"]) for c, v in cells.items()]
    for part in DIFFICULTIES:
        out += ["", f"## {part.capitalize()} tasks", "", HEAD]
        out += [_row(c, v[part]) for c, v in cells.items()]
    templates = sorted({t for v in cells.values() for t in v["by_template"]})
    out += [
        "",
        "## Success by task template",
        "",
        "| Template | " + " | ".join(cells) + " |",
        "|---|" + "---|" * len(cells),
    ]
    for t in templates:
        vals = []
        for v in cells.values():
            s = v["by_template"].get(t, {})
            vals.append(f"{s['successes']}/{s['n']}" if s.get("n") else "")
        out.append(f"| {t} | " + " | ".join(vals) + " |")
    out += [
        "",
        "## Failure reasons",
        "",
        "| Cell | "
        + " | ".join(["rule_error", "wrong_end_state", "unparseable", "max_tokens", "refusal"])
        + " |",
        "|---|---|---|---|---|---|",
    ]
    for c, v in cells.items():
        f = v["all"].get("failures", {})
        out.append(
            f"| {c} | "
            + " | ".join(
                str(f.get(k, 0))
                for k in ["rule_error", "wrong_end_state", "unparseable", "max_tokens", "refusal"]
            )
            + " |"
        )
    er = res["expert_repeat"]
    if er:
        out += [
            "",
            "## Expert tier, run twice (Sonnet cells)",
            "",
            "Pooled CIs resample whole tasks, so a task's two runs are not counted as independent.",
            "",
            "| Cell | Repeat 1 | Repeat 2 | Pooled (95% CI) | Same outcome in both runs |",
            "|---|---|---|---|---|",
        ]
        for c, v in er.items():
            p = v["pooled"]
            out.append(
                f"| {c} | {v['repeat1']['successes']}/{v['repeat1']['n']} "
                f"| {v['repeat2']['successes']}/{v['repeat2']['n']} "
                f"| {_pct(p['success_rate'])} ({_pct(p['ci95'][0])}–{_pct(p['ci95'][1])}) "
                f"| {v['same_outcome']}/{v['pairs']} |"
            )
    out += [
        "",
        "## Every failed plan",
        "",
        "| Cell | Run | Task | Tier | Template | Reason | Detail |",
        "|---|---|---|---|---|---|---|",
    ]
    for f in res["failures"]:
        detail = (f["error"] or "").replace("|", "/")
        out.append(
            f"| {f['cell']} | {f['repeat']} | {f['task_id']} | {f['difficulty']} "
            f"| {f['template']} | {f['reason']} | {detail} |"
        )
    out.append("")
    return "\n".join(out)


def main() -> None:
    res = build()
    (RESULTS / "results.json").write_text(json.dumps(res, indent=1) + "\n")
    (ROOT / "RESULTS.md").write_text(markdown(res))
    print(markdown(res))


if __name__ == "__main__":
    main()
