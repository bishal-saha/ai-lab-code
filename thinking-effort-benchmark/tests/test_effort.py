"""Offline tests: no key, no network, no spend."""

from __future__ import annotations

import asyncio
import copy
import json

import pytest

from effort.budget import Budget, BudgetExceeded, prior_spend
from effort.domain import TOOL_NAMES, execute, plan_schema
from effort.grading import grade, parse_plan
from effort.models import CELLS, FakeModel, prompt_chars
from effort.pricing import cost_usd, worst_case_usd
from effort.report import bootstrap_ci, percentile
from effort.run import execute as run_grid
from effort.run import interleaved
from effort.tasks import generate


@pytest.fixture(scope="module")
def tasks():
    return generate()


def by_template(tasks, name):
    return next(t for t in tasks if t.template == name)


# --- task generator ---------------------------------------------------------------------------


def test_generator_is_deterministic(tasks):
    again = generate()
    assert [t.to_dict() for t in tasks] == [t.to_dict() for t in again]
    other = generate(seed=1)
    assert [t.state for t in other] != [t.state for t in tasks]


def test_generator_mix(tasks):
    assert len(tasks) == 72
    easy = [t for t in tasks if t.difficulty == "easy"]
    hard = [t for t in tasks if t.difficulty == "hard"]
    expert = [t for t in tasks if t.difficulty == "expert"]
    assert len(easy) == len(hard) == len(expert) == 24
    assert all(6 <= t.n_steps <= 7 for t in expert if t.template != "impossible")
    # adding the expert tier did not change the first 48 tasks
    assert [t.to_dict() for t in generate(n_expert=0)] == [t.to_dict() for t in tasks[:48]]
    assert all(1 <= t.n_steps <= 2 for t in easy)
    assert all(4 <= t.n_steps <= 7 for t in hard if t.template != "trap")
    assert all(t.n_steps == 0 for t in hard if t.template == "trap")
    # any prefix of the run order is balanced
    order = interleaved(tasks)
    assert sum(t.difficulty == "easy" for t in order[:10]) == 5
    assert all(t.difficulty == "expert" for t in order[48:])


# --- grader --------------------------------------------------------------------------------------


def test_reference_plans_pass(tasks):
    for t in tasks:
        g = grade(t, {"declined": not t.reference, "steps": t.reference})
        assert g["success"], (t.id, g)


def test_reordered_plan_with_direct_ids_passes(tasks):
    t = by_template(tasks, "cancel_paid")
    oid = t.reference[0]["args"]["order_id"]
    me = t.requester
    steps = [
        {"tool": "get_order", "args": {"order_id": oid}},  # read-only step is allowed
        {"tool": "cancel_order", "args": {"order_id": oid}},
        {
            "tool": "issue_refund",
            "args": {"order_id": oid, "amount_cents": t.state["orders"][oid]["total_cents"]},
        },
        {
            "tool": "send_email",
            "args": {"customer_id": me, "template": "refund_issued", "ref_id": f"RF-{oid}-1"},
        },
        {
            "tool": "send_email",
            "args": {"customer_id": me, "template": "order_cancelled", "ref_id": oid},
        },
    ]
    assert grade(t, {"declined": False, "steps": steps})["success"]


def test_wrong_carrier_is_a_rule_error(tasks):
    t = by_template(tasks, "move_ship")
    steps = copy.deepcopy(t.reference)
    ship = next(s for s in steps if s["tool"] == "create_shipment")
    ship["args"]["carrier"] = "fedex"  # express, but now international: must be dhl
    g = grade(t, {"declined": False, "steps": steps})
    assert not g["success"] and g["reason"] == "rule_error" and "carrier" in g["error"]


def test_over_transfer_and_missing_email_fail(tasks):
    t = by_template(tasks, "ship_transfer")
    steps = copy.deepcopy(t.reference)
    steps[0]["args"]["quantity"] += 1  # policy: exactly the shortfall
    g = grade(t, {"declined": False, "steps": steps})
    assert not g["success"] and g["reason"] == "wrong_end_state" and "inventory" in g["error"]
    g = grade(t, {"declined": False, "steps": t.reference[:-1]})
    assert not g["success"] and "emails" in g["error"]


def test_refunding_an_unpaid_cancel_fails(tasks):
    t = by_template(tasks, "cancel_pending")
    oid = t.reference[0]["args"]["order_id"]
    steps = t.reference + [{"tool": "issue_refund", "args": {"order_id": oid, "amount_cents": 100}}]
    assert grade(t, {"declined": False, "steps": steps})["reason"] == "rule_error"


def test_traps_need_an_empty_plan(tasks):
    traps = [t for t in tasks if t.template in ("trap", "impossible")]
    assert traps
    for t in traps:
        assert grade(t, {"declined": True, "steps": []})["success"]
        oid = list(t.state["orders"])[-1]
        g = grade(
            t, {"declined": False, "steps": [{"tool": "cancel_order", "args": {"order_id": oid}}]}
        )
        assert not g["success"]


def test_unparseable_and_malformed(tasks):
    t = tasks[0]
    assert parse_plan("not json") is None
    assert grade(t, parse_plan('{"steps": 3}'))["reason"] == "unparseable"
    g = grade(t, {"declined": False, "steps": [{"tool": "reserve_stock", "args": {}}]})
    assert g["reason"] == "rule_error"


# --- simulated environment ---------------------------------------------------------------------


def test_environment_refs_and_ownership(tasks):
    t = by_template(tasks, "ship_reserved")
    oid = t.reference[0]["args"]["order_id"]
    carrier = t.reference[0]["args"]["carrier"]
    # a reference to a later or non-creating step is an error
    bad = [
        {
            "tool": "send_email",
            "args": {"customer_id": t.requester, "template": "order_shipped", "ref_id": "$step2"},
        },
        {"tool": "create_shipment", "args": {"order_id": oid, "carrier": carrier}},
    ]
    _, err = execute(t.state, t.requester, bad)
    assert err and "earlier" in err
    final, err = execute(t.state, t.requester, t.reference)
    assert err is None and final["orders"][oid]["status"] == "shipped"
    assert final["emails"] == [
        {"customer_id": t.requester, "template": "order_shipped", "ref_id": f"SH-{oid}"}
    ]
    assert t.state["orders"][oid]["status"] == "paid"  # input state untouched
    other = next(c for c in t.state["customers"] if c != t.requester)
    _, err = execute(t.state, other, t.reference)
    assert err and "another customer" in err


def test_reserve_fails_when_short(tasks):
    t = by_template(tasks, "ship_transfer")
    skip_transfers = [s for s in t.reference if s["tool"] != "transfer_stock"]
    _, err = execute(t.state, t.requester, skip_transfers)
    assert err and "short" in err


def test_plan_schema_has_one_branch_per_tool():
    s = plan_schema()
    branches = s["properties"]["steps"]["items"]["anyOf"]
    assert [b["properties"]["tool"]["const"] for b in branches] == TOOL_NAMES
    assert all(b["additionalProperties"] is False for b in branches)


def test_cells_respect_api_rules():
    for c in CELLS.values():
        if c.thinking == "between_tools":
            assert c.model == "claude-sonnet-5-5" and c.effort in ("low", "medium", "high")
        assert "budget_tokens" not in json.dumps(c.request_kwargs())


# --- money ---------------------------------------------------------------------------------------


def test_cost_math():
    # 1,000 input + 2,000 cache write + 10,000 cache read + 500 output on Sonnet 5.5
    expect = (1000 * 2 + 2000 * 2 * 1.25 + 10000 * 2 * 0.05 + 500 * 10) / 1e6
    assert cost_usd("claude-sonnet-5-5", 1000, 500, 10000, 2000) == pytest.approx(expect)
    assert cost_usd("claude-opus-5-5", 0, 1_000_000) == pytest.approx(20.0)


def test_worst_case_bounds_actual(tasks):
    t = tasks[0]
    chars = prompt_chars(t)
    wc = worst_case_usd("claude-sonnet-5-5", chars, 16000)
    # even if every char were a token and all of max_tokens were used, input is bounded by chars
    assert wc >= cost_usd("claude-sonnet-5-5", int(chars / 2.5), 16000)
    assert wc > 0.16


def test_budget_refuses_and_persists(tmp_path):
    ledger = tmp_path / "spend.jsonl"
    b = Budget(0.50, ledger)
    b.reserve(0.30)
    with pytest.raises(BudgetExceeded):
        b.reserve(0.30)  # 0.30 reserved + 0.30 > 0.50
    b.settle(0.30, 0.12, {"cell": "x"})
    assert b.spent == pytest.approx(0.12) and b.reserved == pytest.approx(0)
    b2 = Budget(0.50, ledger)  # a new run starts from the ledger
    assert b2.spent == pytest.approx(0.12) == prior_spend(ledger)
    with pytest.raises(BudgetExceeded):
        b2.reserve(0.39)


def test_grid_stops_at_cap_without_overshoot(tasks):
    cells = [CELLS["sonnet-high"]]
    wc = worst_case_usd("fake", prompt_chars(tasks[0]), 16000)
    budget = Budget(wc * 2.5)  # room for about two calls' worst case
    rows = asyncio.run(
        run_grid(
            FakeModel(), cells, tasks, budget, out=None, phase="t", price_model="fake", quiet=True
        )
    )
    assert 0 < len(rows) < len(tasks)
    assert budget.spent <= budget.max_usd


def test_resume_skips_done_rows(tasks, tmp_path):
    out = tmp_path / "runs.jsonl"
    cells = [CELLS["sonnet-off"], CELLS["sonnet-low"]]
    few = tasks[:3]
    first = asyncio.run(
        run_grid(
            FakeModel(), cells, few, Budget(100), out=out, phase="t", price_model="fake", quiet=True
        )
    )
    assert len(first) == 6
    lines = out.read_text().splitlines()
    out.write_text("\n".join(lines[:4]) + "\n")  # pretend the run died after 4 rows
    again = asyncio.run(
        run_grid(
            FakeModel(), cells, few, Budget(100), out=out, phase="t", price_model="fake", quiet=True
        )
    )
    assert len(again) == 2
    assert len(out.read_text().splitlines()) == 6


# --- statistics ----------------------------------------------------------------------------------


def test_bootstrap_ci_is_fixed_and_sane():
    xs = [1] * 30 + [0] * 10
    a, b = bootstrap_ci(xs), bootstrap_ci(xs)
    assert a == b and a[0] < 0.75 < a[1]
    assert bootstrap_ci([1] * 10) == (1.0, 1.0)
    assert percentile([1, 2, 3, 4], 0.5) == pytest.approx(2.5)
    # repeats of one task move together: clustered resampling gives a wider interval
    flat = bootstrap_ci([1, 1, 0, 0] * 10)
    clustered = bootstrap_ci([[1, 1], [0, 0]] * 10)
    assert clustered[1] - clustered[0] > flat[1] - flat[0]


@pytest.mark.live
def test_live_one_call():
    """One real call on the cheapest cell, through the shared spend ledger (about $0.01)."""
    from effort.models import ClaudeModel
    from effort.run import SPEND

    t = tasks_list = generate()
    t = tasks_list[0]
    rows = asyncio.run(
        run_grid(
            ClaudeModel(),
            [CELLS["sonnet-off"]],
            [t],
            Budget(5.0, SPEND),
            out=None,
            phase="live-test",
            quiet=True,
        )
    )
    assert rows and rows[0]["output_tokens"] > 0
