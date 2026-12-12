"""Run the experiment: tier 1 (120 tasks) or tier 2 (60 harder tasks) x 3 arms x repeats.

    uv run cheap-first --make-tasks                 # regenerate tasks/tasks.json from the seed
    uv run cheap-first --dry-run                    # offline fake, $0, nothing written
    uv run cheap-first --spend                      # what the ledger says has been spent
    uv run --env-file .env cheap-first --pilot --max-usd 0.50
    uv run cheap-first --estimate                   # full-run cost from the pilot's measured costs
    uv run --env-file .env cheap-first --repeats 1 --max-usd 3.50   # resumes from results/rows.jsonl
    uv run --env-file .env cheap-first --tier 2 --pilot --max-usd 0.40
    uv run --env-file .env cheap-first --tier 2 --repeats 1 --max-usd 1.80  # results/tier2_rows.jsonl

Then `uv run python -m route.report` writes results/results.json and RESULTS.md.

The cap: every call reserves its worst case first and is refused if it could pass the cap. The
run's cap is min(--max-usd, USD 5.00 - everything already in results/spend.jsonl).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from route.arms import ARMS, run_job
from route.budget import HARD_CAP_USD, Budget, BudgetExceeded, Ledger, run_cap
from route.models import EFFORT, MAX_TOKENS, ClaudeModel, FakeModel
from route.pricing import LARGE, SMALL
from route.tasks import load_tasks, write_tasks
from route.tasks2 import load_tasks2, write_tasks2

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
PILOT_PER_STRATUM = 2  # 3 kinds x 2 difficulties x 2 = 12 tasks


def job_key(row: dict) -> tuple:
    return (row["arm"], row["task"], row["repeat"])


def pilot_tasks(tasks: list[dict]) -> list[dict]:
    picked, seen = [], {}
    for t in tasks:
        k = (t["kind"], t["difficulty"])
        if seen.get(k, 0) < PILOT_PER_STRATUM:
            picked.append(t)
            seen[k] = seen.get(k, 0) + 1
    return picked


def make_jobs(tasks: list[dict], repeats: int, arms: list[str] = ARMS) -> list[dict]:
    # interleaved by task so a drift in the API over the run hits every arm alike
    return [
        {"arm": a, "task": t["id"], "repeat": r}
        for r in range(repeats)
        for t in tasks
        for a in arms
    ]


def done_keys(out: Path | None) -> set[tuple]:
    if not out or not out.exists():
        return set()
    return {job_key(json.loads(x)) for x in out.read_text().splitlines() if x}


async def execute(
    jobs: list[dict],
    tasks: list[dict],
    client,
    budget: Budget,
    ledger: Ledger,
    out: Path | None,
    *,
    small: str = SMALL,
    large: str = LARGE,
    concurrency: int = 6,
    quiet: bool = False,
) -> list[dict]:
    by_id = {t["id"]: t for t in tasks}
    done = done_keys(out)
    gate = asyncio.Semaphore(concurrency)
    run_id = uuid.uuid4().hex[:8]
    rows: list[dict] = []

    async def one(job: dict) -> None:
        if job_key(job) in done:
            return
        async with gate:
            try:
                row = await run_job(
                    client,
                    job["arm"],
                    by_id[job["task"]],
                    job["repeat"],
                    budget,
                    ledger,
                    small,
                    large,
                    run_id,
                )
            except BudgetExceeded:
                return  # not recorded; a later run with room resumes it
            except Exception as err:  # reported, not recorded: resume reruns the job
                print(
                    f"  ! {job_key(job)}: {type(err).__name__}: {err}", file=sys.stderr, flush=True
                )
                return
            rows.append(row)
            if out:
                with out.open("a") as f:
                    f.write(json.dumps(row) + "\n")
            if not quiet:
                print(
                    f"  {row['arm']:8} {row['task']:12} r{row['repeat']} "
                    f"{'ok  ' if row['success'] else 'FAIL'} {'esc' if row['escalated'] else '   '} "
                    f"${row['cost_usd']:.5f}  {row['latency_s']:6.1f}s  (run ${budget.spent:.3f})",
                    flush=True,
                )

    await asyncio.gather(*(one(j) for j in jobs))
    return rows


PILOT2 = {"extract2": 4, "math2": 5, "code2": 3}  # math2: one task per template


def tier_tasks(tier: int) -> list[dict]:
    return load_tasks() if tier == 1 else load_tasks2()


def tier_files(tier: int) -> tuple[Path, Path]:
    """(main rows, pilot rows). Tier 1 keeps the first run's file names untouched."""
    if tier == 1:
        return RESULTS / "rows.jsonl", RESULTS / "pilot.jsonl"
    return RESULTS / "tier2_rows.jsonl", RESULTS / "tier2_pilot.jsonl"


def tier_pilot(tier: int, tasks: list[dict]) -> list[dict]:
    if tier == 1:
        return pilot_tasks(tasks)
    picked, seen = [], {}
    for t in tasks:
        if seen.get(t["kind"], 0) < PILOT2[t["kind"]]:
            picked.append(t)
            seen[t["kind"]] = seen.get(t["kind"], 0) + 1
    return picked


def dry_run() -> int:
    tasks = load_tasks() + load_tasks2()
    problems = []
    for tier in (1, 2):
        sub = [t for t in tasks if t.get("tier", 1) == tier]
        rows = asyncio.run(
            execute(
                make_jobs(sub, 1),
                sub,
                FakeModel(tasks, "fake-small", "fake-large"),
                Budget(1e9),
                Ledger(None),
                None,
                small="fake-small",
                large="fake-large",
                quiet=True,
            )
        )
        print(f"tier {tier} ({len(sub)} tasks)")
        for arm in ARMS:
            rs = [r for r in rows if r["arm"] == arm]
            sr = sum(r["success"] for r in rs) / len(rs)
            cost = sum(r["cost_usd"] for r in rs) / len(rs)
            esc = sum(r["escalated"] for r in rs) / len(rs)
            print(f"  {arm:8} success {sr:6.1%}  ${cost:.5f}/task  escalated {esc:5.1%}")
        if not all(r["success"] and r["calls"][0]["valid"] for r in rows if r["arm"] == "large"):
            problems.append(f"tier {tier}: a reference answer failed its validator or grader")
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print(
        "\nDry run OK: every reference answer passes its grader and validator; costs are the fake's."
    )
    return 0


def estimate(tier: int) -> int:
    """Cost of one full repeat from the pilot's measured per-task costs, by arm and kind."""
    tasks = tier_tasks(tier)
    pilot = tier_files(tier)[1]
    if not pilot.exists():
        print("no pilot yet: run --pilot first", file=sys.stderr)
        return 1
    rows = [json.loads(x) for x in pilot.read_text().splitlines() if x]
    total = 0.0
    strata = sorted({(t["kind"], t["difficulty"]) for t in tasks})
    for arm in ARMS:
        arm_total = 0.0
        for kind, diff in strata:
            rs = [
                r for r in rows if r["arm"] == arm and r["kind"] == kind and r["difficulty"] == diff
            ]
            rs = rs or [r for r in rows if r["arm"] == arm and r["kind"] == kind]
            n = sum(1 for t in tasks if t["kind"] == kind and t["difficulty"] == diff)
            if rs:
                arm_total += n * sum(r["cost_usd"] for r in rs) / len(rs)
        total += arm_total
        print(f"  {arm:8} ${arm_total:.3f} per repeat of {len(tasks)} tasks")
    print(f"  {'all':8} ${total:.3f} per repeat (pilot-based; the pilot had {len(rows)} jobs)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--make-tasks", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--estimate", action="store_true")
    mode.add_argument("--spend", action="store_true")
    mode.add_argument("--pilot", action="store_true", help="a stratified pilot x 3 arms")
    parser.add_argument("--tier", type=int, choices=(1, 2), default=1)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--repeat-from", type=int, default=0, help="first repeat index to run")
    parser.add_argument("--arms", default=",".join(ARMS))
    parser.add_argument("--max-usd", type=float, default=0.50)
    parser.add_argument("--concurrency", type=int, default=6)
    args = parser.parse_args(argv)

    if args.make_tasks:
        print(f"{len(write_tasks())} tier 1 and {len(write_tasks2())} tier 2 tasks written")
        return 0
    if args.dry_run:
        return dry_run()
    if args.estimate:
        return estimate(args.tier)
    RESULTS.mkdir(exist_ok=True)
    ledger = Ledger(RESULTS / "spend.jsonl")
    if args.spend:
        print(f"ledger total ${ledger.total():.6f} of the ${HARD_CAP_USD:.2f} hard cap")
        return 0

    cap = run_cap(args.max_usd, ledger)
    print(f"ledger so far ${ledger.total():.6f}; this run may spend at most ${cap:.4f}")
    if cap <= 0:
        return 1
    tasks = tier_tasks(args.tier)
    rows_file, pilot_file = tier_files(args.tier)
    arms = [a for a in args.arms.split(",") if a]
    if args.pilot:
        jobs, out = make_jobs(tier_pilot(args.tier, tasks), 1, arms), pilot_file
    else:
        jobs = [
            j
            for j in make_jobs(tasks, args.repeat_from + args.repeats, arms)
            if j["repeat"] >= args.repeat_from
        ]
        out = rows_file
    budget = Budget(cap)
    started = datetime.now(UTC).isoformat(timespec="seconds")
    rows = asyncio.run(
        execute(jobs, tasks, ClaudeModel(), budget, ledger, out, concurrency=args.concurrency)
    )
    print(
        f"{len(rows)} jobs this session, ${budget.spent:.6f}; {budget.refused} calls refused by the cap"
    )
    with (RESULTS / "runs.jsonl").open("a") as f:
        f.write(
            json.dumps(
                {
                    "tier": args.tier,
                    "run_id": rows[0]["run_id"] if rows else None,
                    "started": started,
                    "finished": datetime.now(UTC).isoformat(timespec="seconds"),
                    "mode": "pilot" if args.pilot else "full",
                    "repeats": [args.repeat_from, args.repeat_from + args.repeats - 1],
                    "arms": arms,
                    "cap_usd": round(cap, 6),
                    "spent_usd": round(budget.spent, 6),
                    "jobs_recorded": len(rows),
                    "jobs_planned": len(jobs),
                    "calls_refused": budget.refused,
                    "models": {"small": SMALL, "large": LARGE},
                    "effort": EFFORT,
                    "max_tokens": MAX_TOKENS,
                    "anthropic_sdk": version("anthropic"),
                    "python": sys.version.split()[0],
                }
            )
            + "\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
