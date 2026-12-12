"""Turn results/conversations.jsonl and results/spend.jsonl into results/results.json and
RESULTS.md. Every number in RESULTS.md comes from results.json.

    uv run python -m cachelayout.report
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from cachelayout.budget import HARD_CAP_USD
from cachelayout.layouts import LAYOUTS
from cachelayout.pricing import MIN_CACHEABLE, SOURCES, VERIFIED, price_table

ROOT = Path(__file__).resolve().parents[2]


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def _median(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 3) if xs else None


def summarise(convs: list[dict]) -> dict:
    """Per phase, per layout: hit rate, token shares, cost per conversation, latency."""
    by = defaultdict(list)
    for c in convs:
        by[(c["phase"], c["layout"])].append(c)
    out: dict[str, dict] = defaultdict(dict)
    for (phase, layout), cs in sorted(by.items()):
        calls = [x for c in cs for x in c["calls"]]
        read = sum(x["usage"]["cache_read_input_tokens"] for x in calls)
        write = sum(x["usage"]["cache_creation_input_tokens"] for x in calls)
        uncached = sum(x["usage"]["input_tokens"] for x in calls)
        prompt = read + write + uncached
        costs = [c["cost_usd"] for c in cs]
        first_later = [c["calls"][0] for c in cs if c["conv"] > 0 and c["calls"]]
        fl_prompt = sum(x["prompt_tokens"] for x in first_later)
        fl_read = sum(x["usage"]["cache_read_input_tokens"] for x in first_later)
        rest = [x for c in cs for x in c["calls"][1:]]
        r_prompt = sum(x["prompt_tokens"] for x in rest)
        r_read = sum(x["usage"]["cache_read_input_tokens"] for x in rest)
        diag = Counter(
            ((x.get("diagnostics") or {}).get("cache_miss_reason") or {}).get("type", "none")
            if x.get("diagnostics")
            else "null"
            for x in calls
        )
        out[phase][layout] = {
            "description": LAYOUTS[layout],
            "model": cs[0]["model"],
            "conversations": len(cs),
            "calls": len(calls),
            "calls_with_cache_read": sum(
                1 for x in calls if x["usage"]["cache_read_input_tokens"] > 0
            ),
            "prompt_tokens": prompt,
            "cache_read_tokens": read,
            "cache_write_tokens": write,
            "uncached_tokens": uncached,
            "output_tokens": sum(x["usage"]["output_tokens"] for x in calls),
            "hit_rate": round(read / prompt, 4) if prompt else 0.0,
            "write_share": round(write / prompt, 4) if prompt else 0.0,
            "uncached_share": round(uncached / prompt, 4) if prompt else 0.0,
            "hit_rate_first_call_later_convs": round(fl_read / fl_prompt, 4) if fl_prompt else None,
            "hit_rate_within_conv_calls": round(r_read / r_prompt, 4) if r_prompt else None,
            "cost_per_conv_usd": round(statistics.mean(costs), 6),
            "cost_per_conv_min_usd": round(min(costs), 6),
            "cost_per_conv_max_usd": round(max(costs), 6),
            "cost_total_usd": round(sum(costs), 6),
            "median_ttft_s": _median([x["ttft_s"] for x in calls]),
            "median_total_s": _median([x["total_s"] for x in calls]),
            "median_ttft_s_after_first_call": _median([x["ttft_s"] for x in rest]),
            "diagnostics": dict(diag),
        }
    for _phase, layouts in out.items():
        base = layouts.get("L1", {}).get("cost_per_conv_usd")
        for s in layouts.values():
            s["cost_ratio_vs_L1"] = round(s["cost_per_conv_usd"] / base, 3) if base else None
    return dict(out)


def latency_by_cache(convs: list[dict]) -> dict:
    """Median TTFT of calls that read most of their prompt from cache vs calls that read none."""
    out = {}
    for phase in sorted({c["phase"] for c in convs}):
        calls = [x for c in convs if c["phase"] == phase for x in c["calls"]]
        hot = [
            x["ttft_s"]
            for x in calls
            if x["usage"]["cache_read_input_tokens"] >= 0.8 * x["prompt_tokens"]
        ]
        cold = [x["ttft_s"] for x in calls if x["usage"]["cache_read_input_tokens"] == 0]
        out[phase] = {
            "calls_mostly_cached": len(hot),
            "median_ttft_s_mostly_cached": _median(hot),
            "calls_no_cache_read": len(cold),
            "median_ttft_s_no_cache_read": _median(cold),
        }
    return out


def build(results: Path = ROOT / "results") -> dict:
    convs = _jsonl(results / "conversations.jsonl")
    spend = _jsonl(results / "spend.jsonl")
    run = json.loads((results / "run.json").read_text()) if (results / "run.json").exists() else {}
    calls = [x for c in convs for x in c["calls"]]
    by_phase = defaultdict(float)
    for s in spend:
        by_phase[s["phase"]] += s["cost_usd"]
    stamps = sorted(s["at"] for s in spend)
    return {
        "experiment": "Cache Hit or Miss: Prompt Layout and Prompt-Caching Cost, Measured",
        "models": sorted({c["model"] for c in convs}),
        "sdk_versions": sorted({c["sdk"] for c in convs}),
        "first_call_at": stamps[0] if stamps else None,
        "last_call_at": stamps[-1] if stamps else None,
        "prices_usd_per_mtok": price_table(),
        "prices_verified": VERIFIED,
        "sources": SOURCES,
        "min_cacheable_tokens": {k: v for k, v in MIN_CACHEABLE.items() if k != "fake"},
        "hard_cap_usd": HARD_CAP_USD,
        "spend": {
            "total_usd": round(sum(s["cost_usd"] for s in spend), 6),
            "billed_calls": len(spend),
            "by_phase_usd": {k: round(v, 6) for k, v in sorted(by_phase.items())},
            "calls_in_unfinished_conversations": len(spend) - len(calls),
        },
        "phases": run,
        "layouts": LAYOUTS,
        "summary": summarise(convs),
        "latency_by_cache": latency_by_cache(convs),
        "calls": calls,
    }


def _pct(x) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _usd(x) -> str:
    return f"${x:.5f}"


def _s(x) -> str:
    return "n/a" if x is None else f"{x:.2f} s"


def markdown(r: dict) -> str:
    lines = [
        "# RESULTS: Cache Hit or Miss",
        "",
        "Generated by `uv run python -m cachelayout.report` from [`results/results.json`](results/results.json). Do not edit by hand.",
        "",
        f"- Models: {', '.join(r['models'])} · anthropic SDK {', '.join(r['sdk_versions'])}",
        f"- Calls made between {r['first_call_at']} and {r['last_call_at']} (UTC)",
        f"- **Total spend, every run including the pilot: ${r['spend']['total_usd']:.4f}** over {r['spend']['billed_calls']} billed calls (cap ${r['hard_cap_usd']:.2f}); by phase: "
        + ", ".join(f"{k} ${v:.4f}" for k, v in r["spend"]["by_phase_usd"].items()),
        f"- Prices checked {r['prices_verified']}: {r['sources']['pricing']}",
        "",
        "Hit rate = cache_read / (input + cache_creation + cache_read), summed over every call in the layout. "
        "Cost is from each call's reported usage at list prices. Latency is time to the first streamed content delta (TTFT) and to the end of the response, client-side.",
        "",
    ]
    for phase, layouts in r["summary"].items():
        lines += [
            f"## {phase}",
            "",
            "| Layout | What changes | Conversations / calls | Hit rate | Cache write share | Uncached share | Cost per conversation | vs L1 | Median TTFT | Median total |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for lay, s in layouts.items():
            lines.append(
                f"| {lay} | {s['description']} | {s['conversations']} / {s['calls']} | {_pct(s['hit_rate'])} | {_pct(s['write_share'])} | "
                f"{_pct(s['uncached_share'])} | {_usd(s['cost_per_conv_usd'])} | {s['cost_ratio_vs_L1']}x | {_s(s['median_ttft_s'])} | {_s(s['median_total_s'])} |"
            )
        lines += [
            "",
            "Where the hits come from:",
            "",
            "| Layout | Calls with any cache read | Hit rate, first call of conversations 2..N | Hit rate, later calls in a conversation | Cost per conversation, min-max | Cache diagnostics reported |",
            "|---|---|---|---|---|---|",
        ]
        for lay, s in layouts.items():
            diag = ", ".join(f"{k} {v}" for k, v in sorted(s["diagnostics"].items()))
            lines.append(
                f"| {lay} | {s['calls_with_cache_read']} of {s['calls']} | {_pct(s['hit_rate_first_call_later_convs'])} | {_pct(s['hit_rate_within_conv_calls'])} | "
                f"{_usd(s['cost_per_conv_min_usd'])}-{_usd(s['cost_per_conv_max_usd'])} | {diag} |"
            )
        lat = r["latency_by_cache"].get(phase, {})
        if lat:
            lines += [
                "",
                f"Latency by cache state ({phase}, all layouts): median TTFT {_s(lat['median_ttft_s_mostly_cached'])} over {lat['calls_mostly_cached']} calls that read at least 80% of the prompt from cache, "
                f"{_s(lat['median_ttft_s_no_cache_read'])} over {lat['calls_no_cache_read']} calls that read nothing.",
            ]
        lines.append("")
    lines += [
        "## Diagnostics key",
        "",
        "`null`: no comparison (first call of a conversation) or nothing diverged before the last breakpoint. "
        "`system_changed` / `tools_changed` / `messages_changed`: the first point where this request diverged from the previous one in the same conversation. "
        "`unavailable`: model, system and tools match but another prompt-affecting parameter (such as `tool_choice`) changed. "
        "`none`: a diagnostics object with no reason yet (comparison still running).",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    r = build()
    (ROOT / "results" / "results.json").write_text(json.dumps(r, indent=1) + "\n")
    (ROOT / "RESULTS.md").write_text(markdown(r))
    print(markdown(r))


if __name__ == "__main__":
    main()
