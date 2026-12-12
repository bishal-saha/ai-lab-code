"""Reprice committed results from their logged usage, after a price-table fix. Calls no model.

    uv run python -m bill.reprice

Rewrites every derived `cost_usd` field (each call, each summary, each attempt, each ticket) in
results/tickets.jsonl and the archived results/shared-cache-v1/tickets.jsonl from the token counts
the API reported, using pricing.py. Token counts are never touched. Rerun `python -m bill.report`
afterwards to rebuild the tables and charts.

Written for the correction of 11 Dec 2026: Sonnet 5.5 cache reads had been billed at 0.1x input
instead of 0.05x.
"""

from __future__ import annotations

import json
from pathlib import Path

from bill.conditions import HAIKU
from bill.pricing import cost_usd

ROOT = Path(__file__).resolve().parents[2]
FILES = [ROOT / "results" / "tickets.jsonl", ROOT / "results" / "shared-cache-v1" / "tickets.jsonl"]
USAGE = ("input_tokens", "output_tokens", "cache_read", "cache_write")


def _price(model: str, u: dict) -> float:
    return cost_usd(model, u["input_tokens"], u["output_tokens"], u["cache_read"], u["cache_write"])


def reprice_row(row: dict) -> dict:
    """A copy of one ticket row with every cost recomputed from its usage."""
    row = json.loads(json.dumps(row))
    for a in row["attempts"]:
        for c in a["calls"]:
            c["cost_usd"] = _price(c["model"], c)
        for s in a["summaries"]:
            s["cost_usd"] = _price(HAIKU, s)
        a["cost_usd"] = round(
            sum(c["cost_usd"] for c in a["calls"]) + sum(s["cost_usd"] for s in a["summaries"]), 6
        )
    row["cost_usd"] = round(sum(a["cost_usd"] for a in row["attempts"]), 6)
    return row


def _usage(row: dict) -> list:
    return [
        [[c[k] for k in USAGE] for c in a["calls"]]
        + [[s[k] for k in USAGE] for s in a["summaries"]]
        for a in row["attempts"]
    ]


def reprice_file(path: Path) -> tuple[float, float]:
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    new = [reprice_row(r) for r in rows]
    assert all(_usage(a) == _usage(b) for a, b in zip(rows, new, strict=True))
    path.write_text("".join(json.dumps(r) + "\n" for r in new))
    return sum(r["cost_usd"] for r in rows), sum(r["cost_usd"] for r in new)


def main() -> None:
    for path in FILES:
        before, after = reprice_file(path)
        print(f"{path.relative_to(ROOT)}: USD {before:.4f} -> {after:.4f}")


if __name__ == "__main__":
    main()
