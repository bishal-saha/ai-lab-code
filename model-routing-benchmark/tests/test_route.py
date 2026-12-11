"""Offline tests: no key, no network, the fake model only."""

from __future__ import annotations

import asyncio
import json
import os

import pytest

from route import grading
from route.arms import run_job
from route.budget import Budget, BudgetExceeded, Ledger, run_cap
from route.models import MAX_TOKENS, FakeModel, flawed_response, ideal_response
from route.pricing import LARGE, SMALL, cost_usd, input_bound, worst_case_usd
from route.report import bootstrap, summarise
from route.run import execute, make_jobs, pilot_tasks
from route.tasks import SYSTEM_PROMPT, build_tasks, load_tasks

TASKS = load_tasks()
BY_ID = {t["id"]: t for t in TASKS}


def fake() -> FakeModel:
    return FakeModel(TASKS, "fake-small", "fake-large")


def test_tasks_are_deterministic_and_match_the_stored_file():
    assert build_tasks() == TASKS
    assert len(TASKS) == 120
    kinds = {(t["kind"], t["difficulty"]) for t in TASKS}
    assert len(kinds) == 6
    assert len({t["prompt"] for t in TASKS}) == len(TASKS)


@pytest.mark.parametrize("task", TASKS[:45:5] + TASKS[45:90:5], ids=lambda t: t["id"])
def test_right_answers_pass_validator_and_grader(task):
    text = ideal_response(task)
    assert grading.validate(task, text)[0]
    assert grading.grade(task, text)[0]


def test_every_reference_solution_passes_its_hidden_tests():
    for t in (t for t in TASKS if t["kind"] == "code"):
        assert grading.grade_code(t, ideal_response(t)) == (True, "ok"), t["id"]


def test_extraction_validator_catches_shape_but_not_a_plausible_distractor():
    t = next(t for t in TASKS if t["kind"] == "extract" and t["difficulty"] == "hard")
    good = dict(t["key"])
    assert grading.validate_extract(t, "no json here")[0] is False
    assert grading.validate_extract(t, json.dumps({**good, "due_date": "27/04/2027"})) == (
        False,
        "due_date",
    )
    assert (
        grading.validate_extract(t, json.dumps({**good, "contact_email": "x@y.example"}))[1]
        == "contact_email"
    )
    missing = {k: v for k, v in good.items() if k != "line_items"}
    assert grading.validate_extract(t, json.dumps(missing))[0] is False
    # the replaced invoice id is in the text, so the key-free validator accepts it; the grader does not
    old = t["document"].split("replaces ")[1].split(",")[0]
    wrong = json.dumps({**good, "invoice_id": old})
    assert grading.validate_extract(t, wrong)[0] is True
    assert grading.grade_extract(t, wrong) == (False, "wrong: invoice_id")
    # a fenced JSON reply is still parsed
    assert grading.grade_extract(t, "```json\n" + json.dumps(good) + "\n```")[0]


def test_math_format_validator_and_grader():
    t = next(t for t in TASKS if t["kind"] == "math")
    k = t["key"]
    assert grading.validate_math(t, f"work\nANSWER: {k}") == (True, "ok")
    assert grading.validate_math(t, f"The answer is {k}.")[0] is False
    assert grading.validate_math(t, f"ANSWER: {k}\nHope that helps")[0] is False
    assert grading.validate_math(t, "ANSWER: 1,234")[0] is False
    assert grading.grade_math(t, f"ANSWER: {k + 1}") == (False, f"got {k + 1}")


def test_code_sandbox_public_vs_hidden_timeout_and_no_network():
    t = next(t for t in TASKS if t.get("spec") == "camel-snake")
    # passes the two public examples (no runs of capitals in them), fails the hidden tests
    naive = "```python\nimport re\ndef camel_to_snake(name):\n    return re.sub(r'([a-z0-9])([A-Z])', r'\\1_\\2', name).lower()\n```"
    assert grading.validate_code(t, naive) == (True, "ok")
    assert grading.grade_code(t, naive)[0] is False
    loop = "```python\ndef camel_to_snake(name):\n    while True:\n        pass\n```"
    assert grading.validate_code(t, loop)[0] is False
    net = (
        "```python\nimport socket\ndef camel_to_snake(name):\n"
        "    socket.create_connection(('example.com', 80), timeout=1)\n    return name\n```"
    )
    r = grading.run_tests(grading.extract_code(net), "camel_to_snake", t["public_tests"])
    assert r["passed"] == 0
    assert grading.validate_code(t, "no code")[1] == "no code block"
    assert (
        grading.validate_code(t, "```python\ndef other(x):\n    return x\n```")[1]
        == "function not defined"
    )


def test_cost_math_and_worst_case():
    # 1,000 input + 2,000 output on Opus 5.5 at $4 / $20 per MTok
    assert cost_usd(LARGE, 1000, 2000) == pytest.approx(0.004 + 0.04)
    # Haiku 5.5 at $0.10 / $0.50, cache read $0.01, write $0.125
    assert cost_usd(SMALL, 1000, 1000, cache_read=1000, cache_write=1000) == pytest.approx(
        (100 + 500 + 10 + 125) / 1e6
    )
    # above 100k prompt tokens Haiku 5.5 switches to $0.50 / $2.50
    assert cost_usd(SMALL, 100_001, 0) == pytest.approx(100_001 * 0.5 / 1e6)
    w = worst_case_usd(LARGE, 1000, MAX_TOKENS)
    assert w == pytest.approx((1000 * 5.0 + MAX_TOKENS * 20.0) / 1e6)
    assert w >= cost_usd(LARGE, 1000, MAX_TOKENS)
    assert input_bound("abc", overhead=0) == 3


def test_budget_refuses_a_call_whose_worst_case_would_pass_the_cap():
    async def go():
        b = Budget(0.10)
        await b.reserve(0.06)
        with pytest.raises(BudgetExceeded):
            await b.reserve(0.05)  # 0.06 reserved + 0.05 > 0.10
        await b.settle(0.06, 0.01)
        await b.reserve(0.05)  # now 0.01 spent + 0.05 fits
        return b

    b = asyncio.run(go())
    assert b.refused == 1 and b.spent == pytest.approx(0.01)


def test_run_never_sends_a_call_past_the_cap(tmp_path):
    f = fake()
    t = BY_ID["math-001"]
    worst_large = worst_case_usd("fake-large", input_bound(SYSTEM_PROMPT, t["prompt"]), MAX_TOKENS)
    budget = Budget(worst_large * 2.5)  # room for two worst-case large calls, not three
    jobs = [{"arm": "large", "task": t["id"], "repeat": r} for r in range(5)]
    rows = asyncio.run(
        execute(
            jobs,
            TASKS,
            f,
            budget,
            Ledger(None),
            None,
            small="fake-small",
            large="fake-large",
            concurrency=1,
            quiet=True,
        )
    )
    # actual costs are far below the worst case, so more than two fit, but never past the cap
    assert budget.spent <= budget.cap
    assert len(f.calls) == len(rows)
    assert budget.refused == 5 - len(rows) and budget.refused >= 0


def test_hard_cap_subtracts_the_ledger(tmp_path):
    led = Ledger(tmp_path / "spend.jsonl")
    assert run_cap(10.0, led, hard_cap=5.0) == 5.0
    led.append({"cost_usd": 4.25})
    led.append({"cost_usd": 0.5})
    assert led.total() == pytest.approx(4.75)
    assert run_cap(10.0, led, hard_cap=5.0) == pytest.approx(0.25)
    assert run_cap(0.1, led, hard_cap=5.0) == pytest.approx(0.1)
    led.append({"cost_usd": 1.0})
    assert run_cap(10.0, led, hard_cap=5.0) == 0.0


def test_cascade_escalates_only_when_the_validator_fails():
    async def job(task_id: str):
        f = fake()
        row = await run_job(
            f,
            "cascade",
            BY_ID[task_id],
            0,
            Budget(1.0),
            Ledger(None),
            "fake-small",
            "fake-large",
            "t",
        )
        return row, f.calls

    easy = next(t for t in TASKS if t["difficulty"] == "easy")
    row, calls = asyncio.run(job(easy["id"]))
    assert calls == ["fake-small"] and not row["escalated"] and row["success"]
    hard = [t for t in TASKS if t["difficulty"] == "hard"]
    for t in hard:
        row, calls = asyncio.run(job(t["id"]))
        text = row["calls"][0]["text"]
        if row["calls"][0]["valid"]:
            assert calls == ["fake-small"] and not row["escalated"]
        else:
            assert calls == ["fake-small", "fake-large"] and row["escalated"] and row["success"]
        assert row["cost_usd"] == pytest.approx(sum(c["cost_usd"] for c in row["calls"]))
        assert text  # recorded
    # at least one plausible-but-wrong reply goes through unescalated
    plausible = [t for t in hard if t["kind"] != "code" and flawed_response(t)[1] == "plausible"]
    assert plausible


def test_resume_skips_recorded_jobs(tmp_path):
    out = tmp_path / "rows.jsonl"
    tasks = pilot_tasks(TASKS)
    jobs = make_jobs(tasks, 1)
    kw = dict(small="fake-small", large="fake-large", quiet=True)
    first = asyncio.run(execute(jobs[:10], TASKS, fake(), Budget(1.0), Ledger(None), out, **kw))
    f = fake()
    second = asyncio.run(execute(jobs, TASKS, f, Budget(1.0), Ledger(None), out, **kw))
    assert len(first) == 10 and len(second) == len(jobs) - 10
    assert len(out.read_text().splitlines()) == len(jobs)
    keys = [
        (r["arm"], r["task"], r["repeat"]) for r in map(json.loads, out.read_text().splitlines())
    ]
    assert len(set(keys)) == len(keys)


def test_report_stats_and_bootstrap_are_deterministic():
    rows = asyncio.run(
        execute(
            make_jobs(TASKS, 1),
            TASKS,
            fake(),
            Budget(1e9),
            Ledger(None),
            None,
            small="fake-small",
            large="fake-large",
            quiet=True,
        )
    )
    s = summarise(rows, TASKS)
    assert s["arms"]["large"]["success_rate"] == 1.0
    assert s["arms"]["cascade"]["success_rate"] >= s["arms"]["small"]["success_rate"]
    be = s["break_even"]
    expect = (be["large_arm_mean_usd"] - be["small_call_mean_usd"]) / be["escalation_call_mean_usd"]
    assert be["break_even_escalation_rate"] == pytest.approx(expect)
    assert bootstrap(rows, ["large", "small", "cascade"]) == bootstrap(
        rows, ["large", "small", "cascade"]
    )
    lo, hi = s["ci95"]["small"]["success_rate"]
    assert lo <= s["arms"]["small"]["success_rate"] <= hi


@pytest.mark.live
def test_live_one_cheap_call():
    """One capped Haiku call on an easy math task (a fraction of a cent), recorded in the ledger."""
    from route.models import ClaudeModel
    from route.run import RESULTS

    assert os.environ.get("ANTHROPIC_API_KEY")
    t = next(t for t in TASKS if t["kind"] == "math" and t["difficulty"] == "easy")
    ledger = Ledger(RESULTS / "spend.jsonl")
    budget = Budget(run_cap(0.01, ledger))
    row = asyncio.run(
        run_job(ClaudeModel(), "small", t, 0, budget, ledger, SMALL, LARGE, "live-check")
    )
    assert row["calls"][0]["output_tokens"] > 0
