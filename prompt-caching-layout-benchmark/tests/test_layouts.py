"""Offline tests: layouts, cost math, the cap, resume and the report. No key needed."""

from __future__ import annotations

import json

import pytest

from cachelayout.budget import HARD_CAP_USD, Budget, BudgetExceeded
from cachelayout.conversation import customer, run_tool
from cachelayout.layouts import (
    LAYOUTS,
    CallContext,
    breakpoint_count,
    build_request,
    prefix_bytes,
    strip_cache_control,
)
from cachelayout.models import CacheSimulator, FakeModel
from cachelayout.pricing import cost_usd, price_for, worst_case_usd
from cachelayout.report import build, markdown
from cachelayout.run import execute, run_conversation

MSGS = [{"role": "user", "content": [{"type": "text", "text": "Where is shipment FR-1042?"}]}]


def req(layout: str, conv: int = 0, call: int = 0, salt: str = "t:L", clock=None, new_id=None):
    ctx = CallContext(salt=salt, conv=conv, call=call, customer=customer(conv))
    if clock:
        ctx.clock = clock
    if new_id:
        ctx.new_id = new_id
    return build_request(layout, ctx, MSGS)


# ---------------------------------------------------------------- layouts


def test_l1_prefix_is_byte_identical_across_calls_and_conversations():
    a, b, c = req("L1", 0, 0), req("L1", 0, 5), req("L1", 3, 0)
    assert prefix_bytes(a) == prefix_bytes(b) == prefix_bytes(c)
    assert breakpoint_count(a) == 3  # last tool, last system block, automatic tail


def test_l2_differs_every_call_in_system_but_keeps_tools_identical():
    ids = iter(range(100))
    a = req("L2", 0, 0, new_id=lambda: f"id{next(ids)}")
    b = req("L2", 0, 1, new_id=lambda: f"id{next(ids)}")
    assert prefix_bytes(a) != prefix_bytes(b)
    assert prefix_bytes(a, "tools") == prefix_bytes(b, "tools") == prefix_bytes(req("L1"), "tools")
    assert a["system"][0]["text"].startswith("Request id")  # volatile line at the very top
    assert a["system"][1] == req("L1")["system"][1]  # the reference document is untouched


def test_l3_is_stable_within_a_conversation_and_differs_across_customers():
    assert prefix_bytes(req("L3", 0, 0)) == prefix_bytes(req("L3", 0, 6))
    assert customer(0).name != customer(1).name
    assert prefix_bytes(req("L3", 0, 0), "tools") != prefix_bytes(req("L3", 1, 0), "tools")
    assert customer(0).account_id in req("L3", 0, 0)["tools"][0]["description"]


def test_l4_reorders_the_same_tools_between_calls():
    a, b = req("L4", 0, 0), req("L4", 0, 1)
    names = lambda r: [t["name"] for t in r["tools"]]  # noqa: E731
    assert names(a) != names(b)
    assert sorted(names(a)) == sorted(names(b)) == names(req("L1"))
    # same tools, same content: only the order differs
    key = lambda r: sorted(json.dumps(t, sort_keys=True) for t in strip_cache_control(r["tools"]))  # noqa: E731
    assert key(a) == key(b)
    assert "cache_control" in a["tools"][-1]  # the marker follows whatever tool lands last


def test_l5_has_no_cache_control_but_the_same_content_as_l1():
    r = req("L5")
    assert breakpoint_count(r) == 0
    assert "cache_control" not in json.dumps(r)
    assert strip_cache_control(r) == strip_cache_control(req("L1"))


def test_l6_and_l7_keep_l1_prefix_and_alternate_a_parameter():
    assert prefix_bytes(req("L6", 0, 1)) == prefix_bytes(req("L1"))
    assert [req("L6", 0, i)["tool_choice"]["type"] for i in range(4)] == [
        "auto",
        "none",
        "auto",
        "none",
    ]
    assert [req("L7", 0, i)["output_config"]["effort"] for i in range(3)] == [
        "medium",
        "low",
        "medium",
    ]
    assert prefix_bytes(req("L7", 0, 1)) == prefix_bytes(req("L1"))


def test_salt_separates_layouts_and_phases():
    assert prefix_bytes(req("L1", salt="main:L1")) != prefix_bytes(req("L1", salt="main:L6"))
    assert prefix_bytes(req("L1", salt="pilot:L1")) != prefix_bytes(req("L1", salt="main:L1"))


def test_tool_backend_is_deterministic():
    assert run_tool("lookup_shipment", {"shipment_id": "FR-1042"}) == run_tool(
        "lookup_shipment", {"shipment_id": "FR-1042"}
    )


# ---------------------------------------------------------------- cost math


def test_cost_uses_every_cache_field_at_the_right_price():
    u = {
        "input_tokens": 1_000,
        "cache_creation_input_tokens": 10_000,
        "cache_read_input_tokens": 100_000,
        "output_tokens": 200,
    }
    # Haiku 5.5 (prompt 111k > 100k: long-prompt row)
    long = price_for("claude-haiku-5-5", 111_000)
    assert long.input == 0.50
    expect = (1_000 * 0.50 + 10_000 * 0.625 + 100_000 * 0.05 + 200 * 2.50) / 1e6
    assert cost_usd("claude-haiku-5-5", u) == pytest.approx(expect)
    small = {**u, "cache_read_input_tokens": 18_000}
    expect = (1_000 * 0.10 + 10_000 * 0.125 + 18_000 * 0.01 + 200 * 0.50) / 1e6
    assert cost_usd("claude-haiku-5-5", small) == pytest.approx(expect)
    # Sonnet 5.5: cache reads are 0.05x input
    expect = (1_000 * 2.0 + 10_000 * 2.5 + 18_000 * 0.10 + 200 * 10.0) / 1e6
    assert cost_usd("sonnet", small) == pytest.approx(expect)


def test_cost_splits_1h_writes_when_reported():
    u = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 3_000,
        "cache_creation": {"ephemeral_5m_input_tokens": 1_000, "ephemeral_1h_input_tokens": 2_000},
    }
    assert cost_usd("sonnet", u) == pytest.approx((1_000 * 2.5 + 2_000 * 4.0) / 1e6)


def test_worst_case_is_at_least_any_real_bill_for_that_prompt():
    prompt, max_tokens = 19_000, 300
    worst = worst_case_usd("claude-haiku-5-5", prompt, max_tokens)
    for split in [(prompt, 0, 0), (0, prompt, 0), (0, 0, prompt), (4, 18_000, 996)]:
        u = dict(
            zip(
                ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"),
                split,
                strict=True,
            )
        )
        assert cost_usd("claude-haiku-5-5", {**u, "output_tokens": max_tokens}) <= worst + 1e-12


# ---------------------------------------------------------------- the cap


def test_budget_refuses_a_call_whose_worst_case_crosses_the_cap(tmp_path):
    b = Budget(0.01, tmp_path / "spend.jsonl")
    b.check(0.009)
    b.record(0.009, {"phase": "t"})
    with pytest.raises(BudgetExceeded):
        b.check(0.002)
    # spend persists across runs
    assert Budget(0.01, tmp_path / "spend.jsonl").spent == pytest.approx(0.009)
    with pytest.raises(ValueError):
        Budget(HARD_CAP_USD + 0.01)


def test_cap_stops_before_sending_and_keeps_no_partial_conversation(tmp_path):
    model = FakeModel()
    calls_before = model.n
    b = Budget(0.004, tmp_path / "spend.jsonl")  # less than one fake L5 conversation
    execute(model, "t", ["L5"], 3, b, tmp_path, quiet=True)
    assert b.spent <= 0.004
    rows = (
        [json.loads(x) for x in (tmp_path / "conversations.jsonl").read_text().splitlines()]
        if (tmp_path / "conversations.jsonl").exists()
        else []
    )
    assert len(rows) < 3
    spend = [json.loads(x) for x in (tmp_path / "spend.jsonl").read_text().splitlines()]
    assert len(spend) == model.n - calls_before  # every sent call was recorded


# ---------------------------------------------------------------- simulator, resume, report


def test_simulator_bills_layouts_in_the_expected_order(tmp_path):
    model = FakeModel()
    execute(
        model, "t", list(LAYOUTS), 3, Budget(1.0, tmp_path / "spend.jsonl"), tmp_path, quiet=True
    )
    s = build(tmp_path)["summary"]["t"]
    assert s["L5"]["hit_rate"] == 0 and s["L4"]["hit_rate"] == 0
    assert s["L1"]["hit_rate"] > s["L3"]["hit_rate"] > s["L2"]["hit_rate"] > 0
    assert (
        s["L4"]["cost_per_conv_usd"] > s["L5"]["cost_per_conv_usd"] > s["L1"]["cost_per_conv_usd"]
    )
    assert (
        s["L1"]["hit_rate_first_call_later_convs"] > 0.9
    )  # conversation 2+ reads conversation 1's prefix
    assert s["L3"]["hit_rate_first_call_later_convs"] == 0  # a per-customer prefix is not shared


def test_resume_skips_finished_conversations(tmp_path):
    b = Budget(1.0, tmp_path / "spend.jsonl")
    assert execute(FakeModel(), "t", ["L1", "L2"], 2, b, tmp_path, quiet=True) == 4
    again = FakeModel()
    assert (
        execute(
            again, "t", ["L1", "L2"], 3, Budget(1.0, tmp_path / "spend.jsonl"), tmp_path, quiet=True
        )
        == 2
    )
    rows = [json.loads(x) for x in (tmp_path / "conversations.jsonl").read_text().splitlines()]
    assert sorted((r["layout"], r["conv"]) for r in rows) == [
        (lay, c) for lay in ("L1", "L2") for c in range(3)
    ]
    salts = json.loads((tmp_path / "run.json").read_text())
    assert list(salts) == ["t"]  # the phase nonce was reused, not regenerated


def test_conversation_is_append_only_and_costs_add_up(tmp_path):
    model = FakeModel()
    sent: list[dict] = []
    real = model.call

    def spy(r, prev):
        sent.append(r)
        return real(r, prev)

    model.call = spy
    row = run_conversation(
        model, "L1", 0, "t:L1", Budget(1.0), {"phase": "t", "model": "fake", "sdk": "x"}
    )
    for a, b in zip(sent, sent[1:], strict=False):
        assert b["messages"][: len(a["messages"])] == a["messages"]
    assert row["cost_usd"] == pytest.approx(sum(cost_usd("fake", c["usage"]) for c in row["calls"]))
    assert len(row["calls"]) == 8  # four questions, a tool call and an answer each


def test_report_renders_from_results(tmp_path):
    execute(
        FakeModel(),
        "t",
        ["L1", "L5"],
        2,
        Budget(1.0, tmp_path / "spend.jsonl"),
        tmp_path,
        quiet=True,
    )
    r = build(tmp_path)
    md = markdown(r)
    assert "| L1 |" in md and "| L5 |" in md and "1.0x" in md
    assert r["spend"]["total_usd"] == pytest.approx(
        sum(c["cost_usd"] for c in r["calls"]), abs=1e-6
    )


def test_simulator_respects_minimum_cacheable_length():
    sim = CacheSimulator(min_tokens=10_000_000)
    u = sim.usage(req("L1"), 10)
    assert u["cache_creation_input_tokens"] == 0 and u["cache_read_input_tokens"] == 0
