"""Turn the raw rows into results/results.json and RESULTS.md.

    uv run python -m route.report

Every number in RESULTS.md is read from the summary written to results.json in the same run.
Confidence intervals are percentile bootstraps over tasks (all repeats of a resampled task move
together), 2,000 resamples, fixed seed, the same resample for every arm so differences are paired.
"""

from __future__ import annotations

import json
import random
import statistics
from collections import Counter
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from route.arms import ARMS
from route.budget import HARD_CAP_USD, Ledger
from route.models import EFFORT, MAX_TOKENS
from route.pricing import LARGE, PRICE_SOURCE, PRICES, PRICES_VERIFIED, SMALL
from route.tasks import SEED, SYSTEM_PROMPT, load_tasks
from route.tasks2 import SEED2, load_tasks2

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
BOOT_N, BOOT_SEED = 2000, 20271


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x]


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def arm_stats(rows: list[dict]) -> dict[str, float]:
    n = len(rows)
    succ = sum(r["success"] for r in rows)
    cost = sum(r["cost_usd"] for r in rows)
    return {
        "n": n,
        "success_rate": succ / n if n else float("nan"),
        "mean_cost_usd": cost / n if n else float("nan"),
        "cost_per_success_usd": cost / succ if succ else float("nan"),
        "escalation_rate": sum(r["escalated"] for r in rows) / n if n else float("nan"),
    }


def bootstrap(rows: list[dict], arms: list[str]) -> dict[str, Any]:
    """Percentile CIs per arm, plus paired differences against the large arm."""
    by_task: dict[str, dict[str, list[dict]]] = {}
    for r in rows:
        by_task.setdefault(r["task"], {}).setdefault(r["arm"], []).append(r)
    ids = sorted(by_task)
    rng = random.Random(BOOT_SEED)
    draws: dict[str, dict[str, list[float]]] = {a: {} for a in arms}
    diffs: dict[str, dict[str, list[float]]] = {a: {"success": [], "cost_ratio": []} for a in arms}
    for _ in range(BOOT_N):
        sample = [rng.choice(ids) for _ in ids]
        stats = {}
        for a in arms:
            rs = [r for t in sample for r in by_task[t].get(a, [])]
            stats[a] = arm_stats(rs)
            for k, v in stats[a].items():
                if k != "n":
                    draws[a].setdefault(k, []).append(v)
        if "large" in stats:
            for a in arms:
                diffs[a]["success"].append(
                    stats[a]["success_rate"] - stats["large"]["success_rate"]
                )
                diffs[a]["cost_ratio"].append(
                    stats[a]["mean_cost_usd"] / stats["large"]["mean_cost_usd"]
                )
    ci = {
        a: {k: [pct(v, 0.025), pct(v, 0.975)] for k, v in d.items() if all(x == x for x in v)}
        for a, d in draws.items()
    }
    dci = {
        a: {k: [pct(v, 0.025), pct(v, 0.975)] for k, v in d.items() if v} for a, d in diffs.items()
    }
    return {"ci95": ci, "vs_large_ci95": dci}


def validator_stats(pairs: list[tuple[dict, dict]]) -> dict[str, Any]:
    """The validator as a detector of wrong replies. Positive = the grader says wrong.
    precision = flagged and wrong / flagged; recall = flagged and wrong / wrong."""
    grid = Counter((c["valid"], c["correct"]) for _, c in pairs)
    tp, fn = grid[(False, False)], grid[(True, False)]
    fp, tn = grid[(False, True)], grid[(True, True)]
    return {
        "n": len(pairs),
        "flagged_and_wrong": tp,
        "passed_but_wrong": fn,
        "flagged_but_correct": fp,
        "passed_and_correct": tn,
        "precision": tp / (tp + fp) if tp + fp else float("nan"),
        "recall": tp / (tp + fn) if tp + fn else float("nan"),
        "reasons_flagged": dict(
            Counter(
                c["validator"].split(":")[0]
                if ":" in c["validator"]
                else c["validator"].split(" ")[0]
                for _, c in pairs
                if not c["valid"]
            )
        ),
        "grader_reasons_passed_but_wrong": dict(
            Counter(c["grader"] for _, c in pairs if c["valid"] and not c["correct"])
        ),
    }


def summarise(rows: list[dict], tasks: list[dict]) -> dict[str, Any]:
    arms = [a for a in ARMS if any(r["arm"] == a for r in rows)]
    out: dict[str, Any] = {"arms": {}}
    for a in arms:
        rs = [r for r in rows if r["arm"] == a]
        lat = [r["latency_s"] for r in rs]
        calls = [c for r in rs for c in r["calls"]]
        out["arms"][a] = {
            **arm_stats(rs),
            "total_cost_usd": sum(r["cost_usd"] for r in rs),
            "latency_p50_s": pct(lat, 0.5),
            "latency_p95_s": pct(lat, 0.95),
            "mean_output_tokens_per_task": sum(c["output_tokens"] for c in calls) / len(rs),
            "mean_input_tokens_per_task": sum(c["input_tokens"] for c in calls) / len(rs),
            "calls": len(calls),
        }
    out.update(bootstrap(rows, arms))

    # break-even: the cascade costs C_S + e * C_E per task; always-large costs C_L
    if "cascade" in arms and "large" in arms:
        cas = [r for r in rows if r["arm"] == "cascade"]
        c_s = statistics.mean(r["calls"][0]["cost_usd"] for r in cas)
        esc = [r["calls"][1]["cost_usd"] for r in cas if r["escalated"]]
        c_l = out["arms"]["large"]["mean_cost_usd"]
        c_e = statistics.mean(esc) if esc else c_l
        e = out["arms"]["cascade"]["escalation_rate"]
        out["break_even"] = {
            "small_call_mean_usd": c_s,
            "escalation_call_mean_usd": c_e,
            "escalation_call_basis": "measured" if esc else "large-arm mean (no escalations)",
            "large_arm_mean_usd": c_l,
            "measured_escalation_rate": e,
            "break_even_escalation_rate": (c_l - c_s) / c_e,
            "cascade_cost_as_share_of_large": out["arms"]["cascade"]["mean_cost_usd"] / c_l,
        }

    # strata (kinds and difficulties as they occur in this tier)
    strata = {}
    for kind, diff in sorted({(t["kind"], t["difficulty"]) for t in tasks}):
        k = f"{kind}/{diff}"
        strata[k] = {}
        for a in arms:
            rs = [
                r for r in rows if r["arm"] == a and r["kind"] == kind and r["difficulty"] == diff
            ]
            if rs:
                strata[k][a] = arm_stats(rs)
    out["strata"] = strata

    # the validator against the grader: every small-model reply (small arm + the cascade's first
    # call) and, for reference, every large-model reply in the large arm
    small_calls = [(r, r["calls"][0]) for r in rows if r["arm"] in ("small", "cascade")]
    large_calls = [(r, r["calls"][0]) for r in rows if r["arm"] == "large"]
    out["validator"] = {
        "small_replies": validator_stats(small_calls),
        "large_replies": validator_stats(large_calls),
        "small_by_kind": {
            kind: validator_stats([(r, c) for r, c in small_calls if r["kind"] == kind])
            for kind in sorted({t["kind"] for t in tasks})
        },
    }

    # repeat noise
    repeats = sorted({r["repeat"] for r in rows})
    noise = {"repeats": repeats}
    if len(repeats) > 1:
        for a in arms:
            per_task: dict[str, list[bool]] = {}
            for r in rows:
                if r["arm"] == a:
                    per_task.setdefault(r["task"], []).append(r["success"])
            multi = [v for v in per_task.values() if len(v) > 1]
            noise[a] = {
                "tasks_with_2plus_repeats": len(multi),
                "tasks_with_mixed_outcomes": sum(1 for v in multi if len(set(v)) > 1),
                "success_rate_by_repeat": {
                    str(k): arm_stats([r for r in rows if r["arm"] == a and r["repeat"] == k])[
                        "success_rate"
                    ]
                    for k in repeats
                    if any(r["arm"] == a and r["repeat"] == k for r in rows)
                },
            }
    out["noise"] = noise

    all_calls = [c for r in rows for c in r["calls"]]
    out["cache"] = {
        "calls": len(all_calls),
        "cache_read_tokens": sum(c["cache_read"] for c in all_calls),
        "cache_write_tokens": sum(c["cache_write"] for c in all_calls),
        "calls_with_cache_read": sum(1 for c in all_calls if c["cache_read"] > 0),
    }
    out["stop_reasons"] = dict(Counter(f"{c['model']}:{c['stop_reason']}" for c in all_calls))
    out["models_reported"] = sorted({c["model_reported"] for c in all_calls})
    out["tasks_covered"] = len({r["task"] for r in rows})
    out["tasks_total"] = len(tasks)
    return out


TIERS = {
    "tier1": {
        "label": "tier 1 (easy)",
        "tier": 1,
        "rows": "rows.jsonl",
        "pilot": "pilot.jsonl",
        "seed": SEED,
        "about": "120 tasks: invoice-email extraction, one- and multi-step word problems, short functions; "
        "half easy, half hard; the first run, kept exactly as recorded. Validator v1 (format and "
        "presence checks; public examples for code).",
    },
    "tier2": {
        "label": "tier 2 (hard)",
        "tier": 2,
        "rows": "tier2_rows.jsonl",
        "pilot": "tier2_pilot.jsonl",
        "seed": SEED2,
        "about": "60 tasks built to separate the models: nested purchase-invoice extraction with "
        "distractors, five multi-step money and unit problems with intermediate values, fifteen "
        "edge-case functions. Validator v2 (schema, cross-field and reconciliation checks against "
        "facts stated in the document; public examples for code).",
    },
}


def task_tier(task_id: str) -> int:
    return 2 if task_id.split("-")[0].endswith("2") else 1


def build() -> dict[str, Any]:
    runs = read_jsonl(RESULTS / "runs.jsonl")
    ledger = read_jsonl(RESULTS / "spend.jsonl")
    spend_total = Ledger(RESULTS / "spend.jsonl").total()
    tiers: dict[str, Any] = {}
    for name, cfg in TIERS.items():
        tasks = load_tasks() if cfg["tier"] == 1 else load_tasks2()
        rows = read_jsonl(RESULTS / cfg["rows"])
        pilot = read_jsonl(RESULTS / cfg["pilot"])
        pilot_ids = {r["run_id"] for r in pilot}
        entries = [e for e in ledger if task_tier(e["task"]) == cfg["tier"]]
        tiers[name] = {
            "label": cfg["label"],
            "about": cfg["about"],
            "task_seed": cfg["seed"],
            "tasks": len(tasks),
            "spend": {
                "ledger_usd": round(sum(e["cost_usd"] for e in entries), 6),
                "pilot_usd": round(
                    sum(e["cost_usd"] for e in entries if e["run_id"] in pilot_ids), 6
                ),
                "main_usd": round(
                    sum(e["cost_usd"] for e in entries if e["run_id"] not in pilot_ids), 6
                ),
                "main_usd_in_recorded_rows": round(sum(r["cost_usd"] for r in rows), 6),
                "calls": len(entries),
            },
            "summary": summarise(rows, tasks) if rows else None,
            "pilot_summary": summarise(pilot, tasks) if pilot else None,
            "rows": rows,
            "pilot_rows": pilot,
        }
    data = {
        "experiment": "Cheap First: Model Routing vs One Big Model, Measured",
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "run_dates": sorted({e["ts"][:10] for e in ledger}),
        "models": {"small": SMALL, "large": LARGE},
        "prices_usd_per_mtok": {m: PRICES[m] for m in (SMALL, LARGE)},
        "price_source": PRICE_SOURCE,
        "prices_verified": PRICES_VERIFIED,
        "anthropic_sdk": sorted({r["anthropic_sdk"] for r in runs}) or [version("anthropic")],
        "request": {
            "effort": EFFORT,
            "max_tokens": MAX_TOKENS,
            "thinking": "adaptive (model default; not configurable off on Claude Opus 5.5)",
            "cache_control": "not set",
            "system_prompt": SYSTEM_PROMPT,
        },
        "spend": {
            "hard_cap_usd": HARD_CAP_USD,
            "ledger_total_usd": round(spend_total, 6),
            "ledger_calls": len(ledger),
            "by_tier_usd": {k: v["spend"]["ledger_usd"] for k, v in tiers.items()},
        },
        "runs": runs,
        "tiers": tiers,
    }
    (RESULTS / "results.json").write_text(json.dumps(data, indent=1) + "\n")
    (ROOT / "RESULTS.md").write_text(render(data))
    return data


def money(x: float) -> str:
    return f"${x:.5f}" if x == x else "n/a"


def rate(x: float) -> str:
    return f"{x:.1%}" if x == x else "n/a"


def ci(c: list[float] | None, fmt) -> str:
    return f"{fmt(c[0])} to {fmt(c[1])}" if c else "n/a"


def render_tier(t: dict) -> list[str]:
    s = t["summary"]
    L = [f"## {t['label'][0].upper() + t['label'][1:]}\n", t["about"] + "\n"]
    if not s:
        return L + ["No main run recorded for this tier.\n"]
    A = s["arms"]
    arms = list(A)
    L.append(
        f"Tasks covered: {s['tasks_covered']} of {s['tasks_total']} (seed {t['task_seed']}); repeats "
        f"{s['noise']['repeats']}; spend ${t['spend']['ledger_usd']:.4f} (pilot ${t['spend']['pilot_usd']:.4f}, "
        f"main ${t['spend']['main_usd']:.4f}).\n"
    )
    L.append("### Per arm\n")
    L.append(
        "| Arm | Jobs | Success (95% CI) | Mean cost / task (95% CI) | Cost / successful task (95% CI) | Escalated (95% CI) | p50 latency | p95 latency |"
    )
    L.append("|---|---|---|---|---|---|---|---|")
    for a in arms:
        x, c = A[a], s["ci95"].get(a, {})
        esc = (
            f"{rate(x['escalation_rate'])} ({ci(c.get('escalation_rate'), rate)})"
            if a == "cascade"
            else "-"
        )
        L.append(
            f"| {a} | {x['n']} | {rate(x['success_rate'])} ({ci(c.get('success_rate'), rate)}) | "
            f"{money(x['mean_cost_usd'])} ({ci(c.get('mean_cost_usd'), money)}) | "
            f"{money(x['cost_per_success_usd'])} ({ci(c.get('cost_per_success_usd'), money)}) | "
            f"{esc} | {x['latency_p50_s']:.1f} s | {x['latency_p95_s']:.1f} s |"
        )
    L.append("")
    if "large" in A:
        L.append("Paired against always-large (same bootstrap resamples):\n")
        L.append("| Arm | Success minus large (95% CI) | Cost as a share of large (95% CI) |")
        L.append("|---|---|---|")
        for a in arms:
            if a == "large":
                continue
            v = s["vs_large_ci95"][a]
            dsucc = A[a]["success_rate"] - A["large"]["success_rate"]
            share = A[a]["mean_cost_usd"] / A["large"]["mean_cost_usd"]
            L.append(
                f"| {a} | {dsucc * 100:+.1f} pts ({v['success'][0] * 100:+.1f} to {v['success'][1] * 100:+.1f}) | "
                f"{share:.1%} ({v['cost_ratio'][0]:.1%} to {v['cost_ratio'][1]:.1%}) |"
            )
        L.append("")
    if "break_even" in s:
        b = s["break_even"]
        L.append("### Break-even\n")
        L.append(
            f"The cascade costs one small call ({money(b['small_call_mean_usd'])} on average) plus, on escalation, "
            f"one large call ({money(b['escalation_call_mean_usd'])} on average, {b['escalation_call_basis']}). "
            f"Always-large costs {money(b['large_arm_mean_usd'])} per task. The cascade is cheaper while its "
            f"escalation rate stays below **{rate(b['break_even_escalation_rate'])}**; it measured "
            f"**{rate(b['measured_escalation_rate'])}**, for a cost of {rate(b['cascade_cost_as_share_of_large'])} of always-large.\n"
        )
    L.append("### By task kind and difficulty\n")
    L.append(
        "| Stratum | "
        + " | ".join(f"{a} success" for a in arms)
        + " | "
        + " | ".join(f"{a} $/task" for a in arms)
        + " |"
    )
    L.append("|---|" + "---|" * (2 * len(arms)))
    for k, v in s["strata"].items():
        if not v:
            continue
        n = next(iter(v.values()))["n"]
        L.append(
            f"| {k} (n={n}) | "
            + " | ".join(rate(v[a]["success_rate"]) if a in v else "-" for a in arms)
            + " | "
            + " | ".join(money(v[a]["mean_cost_usd"]) if a in v else "-" for a in arms)
            + " |"
        )
    L.append("")
    L.append("### Noise, cache, tokens\n")
    nz = s["noise"]
    if len(nz["repeats"]) > 1:
        for a in arms:
            if a in nz:
                L.append(
                    f"- {a}: {nz[a]['tasks_with_mixed_outcomes']} of {nz[a]['tasks_with_2plus_repeats']} repeated tasks "
                    "changed outcome between repeats; success by repeat "
                    + ", ".join(
                        f"r{k} {rate(v)}" for k, v in nz[a]["success_rate_by_repeat"].items()
                    )
                )
    else:
        L.append(
            "- One repeat per task: run-to-run noise is not measured; the CIs cover task sampling only."
        )
    c = s["cache"]
    L.append(
        f"- Prompt cache: {c['cache_read_tokens']} cache-read and {c['cache_write_tokens']} cache-write tokens over "
        f"{c['calls']} calls ({c['calls_with_cache_read']} calls with a cache read). No `cache_control` was sent."
    )
    for a in arms:
        L.append(
            f"- {a}: {A[a]['mean_input_tokens_per_task']:.0f} input and {A[a]['mean_output_tokens_per_task']:.0f} output "
            f"tokens per task on average (output includes thinking); {A[a]['calls']} calls"
        )
    L.append(
        f"- Stop reasons: {', '.join(f'{k} {v}' for k, v in sorted(s['stop_reasons'].items()))}"
    )
    L.append(f"- Model ids reported by the API: {', '.join(s['models_reported'])}\n")
    if t.get("pilot_summary"):
        p = t["pilot_summary"]
        L.append(
            f"Pilot (not in the tables above): {p['tasks_covered']} tasks x 3 arms, ${t['spend']['pilot_usd']:.4f}; "
            + "; ".join(
                f"{a}: success {rate(x['success_rate'])}, {money(x['mean_cost_usd'])}/task"
                for a, x in p["arms"].items()
            )
            + ".\n"
        )
    return L


def validator_row(name: str, v: dict) -> str:
    return (
        f"| {name} | {v['n']} | {v['flagged_and_wrong']} | {v['passed_but_wrong']} | {v['flagged_but_correct']} | "
        f"{v['passed_and_correct']} | {rate(v['precision'])} | {rate(v['recall'])} |"
    )


def render(d: dict) -> str:
    T = d["tiers"]
    L = ["# Results: Cheap First, Model Routing vs One Big Model\n"]
    L.append(
        "Generated by `uv run python -m route.report` from [`results/results.json`](results/results.json); "
        "every number below is read from that file. The two tiers are separate workloads and are reported "
        "separately; nothing here pools them.\n"
    )
    pr = d["prices_usd_per_mtok"]
    sm, lg = d["models"]["small"], d["models"]["large"]
    L.append(
        f"- Run date(s): {', '.join(d['run_dates'])} · models: small `{sm}`, large `{lg}` · anthropic SDK "
        f"{', '.join(d['anthropic_sdk'])}\n"
        f"- Request: effort `{d['request']['effort']}`, max_tokens {d['request']['max_tokens']}, adaptive "
        "thinking, no `cache_control`; identical system and user prompts in every arm\n"
        f"- Prices (USD per million tokens, input/output): small {pr[sm]['input']}/{pr[sm]['output']}, large "
        f"{pr[lg]['input']}/{pr[lg]['output']}, from {d['price_source']} (read {d['prices_verified']})\n"
        f"- **Total spend (ledger, both tiers, pilots included): ${d['spend']['ledger_total_usd']:.6f}** of the "
        f"${d['spend']['hard_cap_usd']:.2f} cap, over {d['spend']['ledger_calls']} calls: "
        + ", ".join(f"{T[k]['label']} ${v:.6f}" for k, v in d["spend"]["by_tier_usd"].items())
        + "\n"
    )
    for k in T:
        L += render_tier(T[k])
    L.append("## The validator against the grader\n")
    L.append(
        'The validator never sees the answer key; the grader does. Treating "the grader says wrong" as the '
        "positive class: precision is the share of flagged replies that were wrong, recall the share of wrong "
        "replies that were flagged. Small-model replies are the small arm plus the cascade's first call; "
        "large-model replies (large arm) are shown for reference.\n"
    )
    L.append(
        "| Replies | n | Flagged, wrong | Passed, wrong | Flagged, correct | Passed, correct | Precision | Recall |"
    )
    L.append("|---|---|---|---|---|---|---|---|")
    for t in T.values():
        s = t["summary"]
        if not s:
            continue
        v = s["validator"]
        L.append(validator_row(f"{t['label']}, small", v["small_replies"]))
        for kind, vk in v["small_by_kind"].items():
            L.append(validator_row(f"{t['label']}, small, {kind}", vk))
        L.append(validator_row(f"{t['label']}, large", v["large_replies"]))
    L.append("")
    for t in T.values():
        s = t["summary"]
        if s:
            v = s["validator"]["small_replies"]
            L.append(
                f"- {t['label']}: flagged for "
                + (
                    ", ".join(f"{r} {n}" for r, n in sorted(v["reasons_flagged"].items()))
                    or "nothing"
                )
                + "; wrong but passed: "
                + (
                    ", ".join(
                        f"{r} ({n})"
                        for r, n in sorted(v["grader_reasons_passed_but_wrong"].items())
                    )
                    or "none"
                )
            )
    L.append("")
    t1, t2 = T["tier1"]["summary"], T["tier2"]["summary"]
    L.append("## Limitations\n")
    L.append(
        "- Synthetic tasks: invoice documents, word problems and short functions written for this test, "
        "graded exactly but not your traffic. The task mix decides the headline numbers; tier 2 was "
        "calibrated in a pilot to make the small model fail more often, so its mix is chosen, not sampled.\n"
        f"- One run date ({', '.join(d['run_dates'])}), two models, one effort setting (`medium`, the default "
        "for both), one prompt per task. Model behaviour and prices change.\n"
        + (
            f"- Sample size: tier 1 {t1['arms']['large']['n']} jobs per arm ({t1['tasks_covered']} tasks x "
            f"{len(t1['noise']['repeats'])} repeats); "
            if t1
            else "- Sample size: "
        )
        + (
            f"tier 2 {t2['arms']['large']['n']} jobs per arm ({t2['tasks_covered']} tasks x "
            f"{len(t2['noise']['repeats'])} repeats). "
            if t2
            else ""
        )
        + "The CIs resample tasks, keeping a task's repeats together. An arm right on every job gets a "
        "100% to 100% CI: no failure in the sample, not a zero failure rate (rule of three: about 3/n).\n"
        + (
            f"- Calibration missed: tier 2 aimed for a small-model success of roughly 50-85%. Its 12-task "
            f"pilot measured {rate(T['tier2']['pilot_summary']['arms']['small']['success_rate'])}, inside the "
            f"target, so the main run went ahead unchanged; the main run measured "
            f"{rate(t2['arms']['small']['success_rate'])}. The pilot was too small to calibrate on, and the "
            "budget left no room for a third, harder tier.\n"
            if t2 and T["tier2"].get("pilot_summary")
            else ""
        )
        + "- When the cascade never escalates, its break-even uses the large arm's mean cost as the price of an "
        "escalation.\n"
        "- Validators: v1 (tier 1) checks format and presence only; v2 (tier 2) also checks that the reply "
        "reconciles with facts the document states. Both are key-free and cheap; neither can see a consistent "
        "reply built on a wrong reading. A self-consistency or judge validator would escalate differently and "
        "cost more.\n"
        "- Latency is wall-clock from this machine at a concurrency of 6, network and queueing included; the "
        "cascade's latency is the sum of its calls.\n"
        "- Cost is computed from `response.usage` at list prices, not read from the invoice. A job refused by "
        "the cap mid-cascade is not recorded, but its first call's cost is in the ledger, so the ledger total "
        "can exceed the sum of recorded rows.\n"
    )
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    out = build()
    print(
        f"wrote results/results.json and RESULTS.md (ledger ${out['spend']['ledger_total_usd']:.6f})"
    )
