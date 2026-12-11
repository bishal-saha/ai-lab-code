"""Run the grid: for each layout, N short tool-using conversations, one after another.

    uv run cache-layout --dry-run                                   # offline fake, $0
    uv run --env-file .env cache-layout --pilot --max-usd 0.5       # 1 conversation per layout
    uv run --env-file .env cache-layout --max-usd 5                 # the main grid; resumes

Every call: build the request for the layout, count its tokens (free endpoint), refuse it if
spend so far + its worst case would pass the cap, send it (streaming), cost it from the usage
fields, and append the cost to results/spend.jsonl. A finished conversation is appended to
results/conversations.jsonl; a rerun skips finished conversations, so an interrupted grid
resumes. A conversation stopped part-way is not kept (its spend is).
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from cachelayout.budget import HARD_CAP_USD, Budget, BudgetExceeded
from cachelayout.conversation import customer, run_tool, user_turns
from cachelayout.layouts import LAYOUTS, CallContext, build_request
from cachelayout.pricing import cost_usd, prompt_tokens, resolve, worst_case_usd

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
MAX_TOKENS = 300  # replies are two sentences or one tool call; the subject is input cost
MAX_CALLS_PER_TURN = 3
COUNT_MARGIN = 1.05  # headroom on the counted prompt for the worst case


def sdk_version() -> str:
    try:
        import anthropic

        return anthropic.__version__
    except Exception:  # pragma: no cover
        return "unknown"


def run_conversation(model, layout: str, conv: int, salt: str, budget: Budget, tag: dict) -> dict:
    """One customer, four questions. Returns the conversation row with one entry per call."""
    c = customer(conv)
    messages: list[dict] = []
    calls: list[dict] = []
    pending: list[dict] = []  # tool results not yet sent (if a turn hit its call limit)
    previous_id = None
    call_idx = 0
    for turn, text in enumerate(user_turns(c)):
        lead = f"[Signed in as {c.name}, account {c.account_id}] " if turn == 0 else ""
        messages.append(
            {"role": "user", "content": [*pending, {"type": "text", "text": lead + text}]}
        )
        pending = []
        for _ in range(MAX_CALLS_PER_TURN):
            ctx = CallContext(salt=salt, conv=conv, call=call_idx, customer=c)
            req = build_request(layout, ctx, messages)
            counted = model.count_tokens(req)
            worst = worst_case_usd(model.model, int(counted * COUNT_MARGIN) + 50, model.max_tokens)
            budget.check(worst)
            reply = model.call(req, previous_id)
            cost = cost_usd(model.model, reply.usage)
            row = {
                **tag,
                "layout": layout,
                "conv": conv,
                "call": call_idx,
                "turn": turn,
                "message_id": reply.id,
                "tool_choice": req["tool_choice"]["type"],
                "counted_prompt_tokens": counted,
                "worst_case_usd": worst,
                "usage": reply.usage,
                "prompt_tokens": prompt_tokens(reply.usage),
                "stop_reason": reply.stop_reason,
                "ttft_s": reply.ttft_s,
                "total_s": reply.total_s,
                "diagnostics": reply.diagnostics,
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            budget.record(cost, row)
            calls.append({**row, "cost_usd": cost})
            previous_id = reply.id
            call_idx += 1
            messages.append({"role": "assistant", "content": reply.content})
            uses = [b for b in reply.content if b["type"] == "tool_use"]
            if not uses:
                break
            results = [
                {
                    "type": "tool_result",
                    "tool_use_id": u["id"],
                    "content": run_tool(u["name"], u["input"]),
                }
                for u in uses
            ]
            messages.append({"role": "user", "content": results})
        else:
            # The turn ran out of calls while a tool result was the last message: carry on.
            if messages[-1]["role"] == "user":
                pending = messages.pop()["content"]
    return {
        **tag,
        "layout": layout,
        "conv": conv,
        "customer": c.name,
        "calls": calls,
        "cost_usd": sum(x["cost_usd"] for x in calls),
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def load_done(path: Path) -> set[tuple[str, str, int]]:
    if not path.exists():
        return set()
    done = set()
    for line in path.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            done.add((r["phase"], r["layout"], r["conv"]))
    return done


def phase_salt(results: Path, phase: str) -> str:
    """A nonce per phase, created once and reused on resume, so no phase reads another's cache."""
    meta_path = results / "run.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    if phase not in meta:
        meta[phase] = {
            "nonce": secrets.token_hex(4),
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        results.mkdir(parents=True, exist_ok=True)
        meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    return meta[phase]["nonce"]


def execute(
    model, phase: str, layouts: list[str], n_conv: int, budget: Budget, results: Path, quiet=False
) -> int:
    convs = results / "conversations.jsonl"
    done = load_done(convs)
    nonce = phase_salt(results, phase)
    tag = {"phase": phase, "model": model.model, "sdk": sdk_version()}
    finished = 0
    for layout in layouts:
        for conv in range(n_conv):
            if (phase, layout, conv) in done:
                continue
            try:
                row = run_conversation(
                    model, layout, conv, f"{phase}-{nonce}:{layout}", budget, tag
                )
            except BudgetExceeded as err:
                print(
                    f"stopped by the cap before {layout} conversation {conv}: {err}",
                    file=sys.stderr,
                )
                return finished
            with convs.open("a") as f:
                f.write(json.dumps(row) + "\n")
            finished += 1
            if not quiet:
                reads = sum(x["usage"]["cache_read_input_tokens"] for x in row["calls"])
                total = sum(x["prompt_tokens"] for x in row["calls"])
                print(
                    f"{phase} {layout} conv {conv}: {len(row['calls'])} calls, hit {reads / max(total, 1):.0%}, "
                    f"${row['cost_usd']:.5f}  (spent ${budget.spent:.4f})"
                )
    return finished


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--dry-run", action="store_true", help="offline fake model, writes to a temp dir"
    )
    ap.add_argument("--pilot", action="store_true", help="1 conversation per layout")
    ap.add_argument("--model", default="haiku", help="haiku (main grid) or sonnet")
    ap.add_argument("--conversations", type=int, default=6)
    ap.add_argument("--layouts", default=",".join(LAYOUTS))
    ap.add_argument(
        "--phase", default=None, help="results label; default pilot-<model> / main-<model>"
    )
    ap.add_argument(
        "--max-usd", type=float, default=HARD_CAP_USD, help="cap on total spend, all runs"
    )
    ap.add_argument("--no-diagnostics", action="store_true")
    ap.add_argument("--results", type=Path, default=None)
    args = ap.parse_args(argv)

    layouts = [x.strip() for x in args.layouts.split(",") if x.strip()]
    n_conv = 1 if args.pilot else args.conversations
    if args.dry_run:
        from cachelayout.models import FakeModel

        results = args.results or Path(tempfile.mkdtemp(prefix="cache-layout-dry-"))
        model = FakeModel(MAX_TOKENS)
        phase = args.phase or "dry"
    else:
        from cachelayout.models import ClaudeModel

        results = args.results or RESULTS
        model = ClaudeModel(resolve(args.model), MAX_TOKENS, diagnostics=not args.no_diagnostics)
        short = "haiku" if "haiku" in model.model else "sonnet"
        phase = args.phase or f"{'pilot' if args.pilot else 'main'}-{short}"
    budget = Budget(args.max_usd, results / "spend.jsonl")
    print(
        f"{phase}: {model.model}, layouts {layouts}, {n_conv} conversation(s) each; spent so far ${budget.spent:.4f} of ${budget.max_usd:.2f}"
    )
    execute(model, phase, layouts, n_conv, budget, results)
    print(f"total spend recorded in {results / 'spend.jsonl'}: ${budget.spent:.4f}")


if __name__ == "__main__":
    main()
