"""Run the grid: tasks x cells, capped, resumable.

    uv run think-harder --dry-run                       # offline fake model, $0, writes nothing
    uv run think-harder --pilot --max-usd 0.5           # a few tasks on every cell -> results/pilot.jsonl
    uv run think-harder --estimate --tasks 48           # project the full grid from the pilot
    uv run think-harder --tasks 48 --cells sonnet-off,sonnet-low --max-usd 5
                                                        # main run -> results/runs.jsonl (resumes)
    uv run python -m effort.report                      # results/results.json + RESULTS.md

`--max-usd` is a cap on the experiment's CUMULATIVE spend: the run starts from the total in
results/spend.jsonl (every billed call ever made, pilots included) and refuses any call whose
worst case would cross the cap.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import anthropic

from effort.budget import Budget, BudgetExceeded
from effort.grading import grade, parse_plan
from effort.models import CELLS, MAX_TOKENS, Cell, ClaudeModel, FakeModel, prompt_chars
from effort.pricing import cost_usd, worst_case_usd
from effort.tasks import Task, generate

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
SPEND = RESULTS / "spend.jsonl"
HARD_CAP_USD = 5.00  # the owner's approved ceiling for this experiment; --max-usd cannot exceed it
PILOT_TASKS = 4


def interleaved(tasks: list[Task]) -> list[Task]:
    """easy, hard, easy, hard..., then the expert tier: any prefix of the first 48 is balanced."""
    easy = [t for t in tasks if t.difficulty == "easy"]
    hard = [t for t in tasks if t.difficulty == "hard"]
    out: list[Task] = []
    for i in range(max(len(easy), len(hard))):
        out += easy[i : i + 1] + hard[i : i + 1]
    # The expert tier was added after the first grid; it runs after the original 48.
    return out + [t for t in tasks if t.difficulty == "expert"]


def done_keys(path: Path) -> set[tuple[str, str, int]]:
    if not path.exists():
        return set()
    rows = [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]
    return {(r["cell"], r["task_id"], r.get("repeat", 1)) for r in rows}


class Gate:
    """Reserve the worst case before a call; wait while other calls hold reservations, stop
    for good when even an idle budget could not afford the call."""

    def __init__(self, budget: Budget):
        self.budget = budget
        self.cond = asyncio.Condition()

    async def acquire(self, wc: float) -> None:
        async with self.cond:
            while True:
                if self.budget.spent + wc > self.budget.max_usd:
                    raise BudgetExceeded(
                        f"spent {self.budget.spent:.4f} + worst case {wc:.4f} > cap "
                        f"{self.budget.max_usd:.2f}"
                    )
                try:
                    self.budget.reserve(wc)
                    return
                except BudgetExceeded:
                    await self.cond.wait()

    async def release(self, wc: float, actual: float, record: dict) -> None:
        async with self.cond:
            self.budget.settle(wc, actual, record)
            self.cond.notify_all()


async def run_one(
    model, cell: Cell, task: Task, gate: Gate, *, price_model: str, phase: str, repeat: int = 1
):
    wc = worst_case_usd(price_model, prompt_chars(task), MAX_TOKENS)
    await gate.acquire(wc)
    actual, reply = 0.0, None
    try:
        reply = await model.plan(cell, task)
        u = reply.usage
        actual = cost_usd(
            price_model, u["input_tokens"], u["output_tokens"], u["cache_read"], u["cache_write"]
        )
    finally:
        await gate.release(
            wc,
            actual,
            {
                "phase": phase,
                "cell": cell.name,
                "task_id": task.id,
                "repeat": repeat,
                "model": cell.model,
            },
        )
    plan = parse_plan(reply.text) if reply.stop_reason not in ("refusal", "max_tokens") else None
    g = grade(task, plan)
    if reply.stop_reason in ("refusal", "max_tokens"):
        g["reason"] = reply.stop_reason
    return {
        "phase": phase,
        "cell": cell.name,
        "model": cell.model,
        "model_id": reply.model_id,
        "effort": cell.effort,
        "thinking": cell.thinking,
        "task_id": task.id,
        "repeat": repeat,
        "difficulty": task.difficulty,
        "template": task.template,
        "ref_steps": task.n_steps,
        **g,
        "declined": bool(plan and plan.get("declined")),
        "stop_reason": reply.stop_reason,
        **reply.usage,
        "cost_usd": actual,
        "latency_s": round(reply.latency_s, 3),
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "plan": reply.text,
    }


async def execute(
    model,
    cells: list[Cell],
    tasks: list[Task],
    budget: Budget,
    *,
    out: Path | None,
    phase: str,
    repeat: int = 1,
    price_model: str | None = None,
    concurrency: int = 4,
    quiet: bool = False,
) -> list[dict]:
    done = done_keys(out) if out else set()
    # Round-robin over cells, so a cap stop leaves every cell with about the same tasks.
    jobs = [(c, t) for t in tasks for c in cells if (c.name, t.id, repeat) not in done]
    gate, sem, rows, stopped = Gate(budget), asyncio.Semaphore(concurrency), [], asyncio.Event()

    async def one(cell: Cell, task: Task) -> None:
        async with sem:
            if stopped.is_set():
                return
            try:
                row = await run_one(
                    model,
                    cell,
                    task,
                    gate,
                    price_model=price_model or cell.model,
                    phase=phase,
                    repeat=repeat,
                )
            except BudgetExceeded as e:
                if not stopped.is_set() and not quiet:
                    print(f"cap reached, stopping: {e}", file=sys.stderr)
                stopped.set()
                return
            except anthropic.BadRequestError as e:
                print(f"400 on {cell.name}/{task.id}: {e.message}", file=sys.stderr)
                stopped.set()
                raise
            except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
                print(f"skipped {cell.name}/{task.id} after retries: {e}", file=sys.stderr)
                return
            rows.append(row)
            if out:
                with out.open("a") as f:
                    f.write(json.dumps(row) + "\n")
            if not quiet:
                print(
                    f"{cell.name:14s} {task.id} {task.difficulty:4s} "
                    f"{'PASS' if row['success'] else 'fail':4s} {row['reason']:15s} "
                    f"out={row['output_tokens']:5d} ${row['cost_usd']:.4f} {row['latency_s']:.1f}s "
                    f"| spent ${budget.spent:.4f}"
                )

    await asyncio.gather(*(one(c, t) for c, t in jobs), return_exceptions=False)
    return rows


def summarise(rows: list[dict]) -> None:
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["cell"], []).append(r)
    for cell, rs in by.items():
        n = len(rs)
        ok = sum(r["success"] for r in rs)
        cost = sum(r["cost_usd"] for r in rs)
        out = sum(r["output_tokens"] for r in rs) / n
        print(
            f"{cell:14s} n={n:3d} pass={ok / n:5.0%} mean_out={out:7.0f} cost/task=${cost / n:.4f}"
        )


def estimate(n_tasks: int, cells: list[str]) -> None:
    path = RESULTS / "pilot.jsonl"
    rows = [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]
    total = 0.0
    for c in cells:
        rs = [r for r in rows if r["cell"] == c]
        if not rs:
            print(f"{c:14s} no pilot rows")
            continue
        per = sum(r["cost_usd"] for r in rs) / len(rs)
        total += per * n_tasks
        print(f"{c:14s} ${per:.4f}/task (pilot n={len(rs)}) -> ${per * n_tasks:.3f} for {n_tasks}")
    print(f"projected ${total:.3f}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="think-harder")
    p.add_argument("--dry-run", action="store_true", help="offline fake model; writes nothing")
    p.add_argument("--pilot", action="store_true", help=f"{PILOT_TASKS} tasks on every cell")
    p.add_argument("--estimate", action="store_true", help="project cost from the pilot")
    p.add_argument("--difficulty", help="only tasks of this difficulty (easy, hard, expert)")
    p.add_argument("--repeat", type=int, default=1, help="repeat number (a second pass = 2)")
    p.add_argument("--tasks", type=int, default=48, help="first N tasks (balanced easy/hard)")
    p.add_argument("--cells", default=",".join(CELLS), help="comma-separated cell names")
    p.add_argument("--max-usd", type=float, default=HARD_CAP_USD, help="cumulative cap")
    p.add_argument("--concurrency", type=int, default=4)
    args = p.parse_args(argv)

    cells = [CELLS[c] for c in args.cells.split(",")]
    tasks = interleaved(generate())

    if args.estimate:
        estimate(args.tasks, [c.name for c in cells])
        return 0
    if args.dry_run:
        rows = asyncio.run(
            execute(
                FakeModel(),
                cells,
                tasks[: args.tasks],
                Budget(1e9),
                out=None,
                phase="dry-run",
                price_model="fake",
                quiet=True,
            )
        )
        summarise(rows)
        return 0

    if args.max_usd > HARD_CAP_USD:
        p.error(f"--max-usd cannot exceed the approved cap of {HARD_CAP_USD:.2f}")
    RESULTS.mkdir(exist_ok=True)
    budget = Budget(args.max_usd, SPEND)
    print(f"cumulative spend so far ${budget.spent:.4f}; cap ${args.max_usd:.2f}")
    if args.pilot:
        out, phase, chosen = RESULTS / "pilot.jsonl", "pilot", tasks[:PILOT_TASKS]
    else:
        out, phase, chosen = RESULTS / "runs.jsonl", "main", tasks[: args.tasks]
        if args.difficulty:
            chosen = [t for t in chosen if t.difficulty == args.difficulty]
    rows = asyncio.run(
        execute(
            ClaudeModel(),
            cells,
            chosen,
            budget,
            out=out,
            phase=phase,
            repeat=args.repeat,
            concurrency=args.concurrency,
        )
    )
    summarise(rows)
    print(f"cumulative spend now ${budget.spent:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
