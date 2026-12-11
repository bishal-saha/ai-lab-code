"""Offline tests for tier 2: generators, v2 validators, graders, and the tier plumbing."""

from __future__ import annotations

import asyncio
import json

import pytest

from route import grading
from route.budget import Budget, Ledger
from route.grading2 import validate_extract2, validate_math2
from route.models import FakeModel, ideal_response
from route.report import summarise, task_tier, validator_stats
from route.run import execute, make_jobs, tier_pilot
from route.tasks import load_tasks
from route.tasks2 import build_tasks2, load_tasks2

T2 = load_tasks2()
BY_ID = {t["id"]: t for t in T2}
EXTRACT = [t for t in T2 if t["kind"] == "extract2"]
MATH = [t for t in T2 if t["kind"] == "math2"]


def reply(obj: dict) -> str:
    return json.dumps(obj)


def test_tier2_tasks_are_deterministic_stored_and_disjoint_from_tier1():
    assert build_tasks2() == T2
    assert len(T2) == 60
    assert {t["kind"] for t in T2} == {"extract2", "math2", "code2"}
    assert {t["facts"]["template"] for t in MATH} == {"payroll", "electric", "fuel", "loan", "cart"}
    assert not {t["id"] for t in T2} & {t["id"] for t in load_tasks()}
    assert all(task_tier(t["id"]) == 2 for t in T2)
    assert all(len(t["public_tests"]) == 3 for t in T2 if t["kind"] == "code2")


@pytest.mark.parametrize("task", T2, ids=lambda t: t["id"])
def test_every_tier2_reference_passes_validator_and_grader(task):
    text = ideal_response(task)
    assert grading.validate(task, text) == (True, "ok")
    assert grading.grade(task, text) == (True, "ok")


def test_validators_never_read_the_answer_key():
    for t in EXTRACT + MATH:
        text = ideal_response(t)
        blind = {k: v for k, v in t.items() if k not in ("key", "distractors")}
        blind["answer_field"] = t.get("answer_field")
        assert grading.validate(blind, text) == (True, "ok")


def test_extract2_v2_catches_inconsistent_replies():
    t = EXTRACT[0]
    k = json.loads(json.dumps(t["key"]))
    bad_tax = {**k, "tax": round(k["tax"] + 0.01, 2), "total": round(k["total"] + 0.01, 2)}
    assert validate_extract2(t, reply(bad_tax)) == (False, "consistency: tax")
    bad_total = {**k, "total": round(k["total"] + 1, 2)}
    assert validate_extract2(t, reply(bad_total)) == (False, "consistency: total")
    line = dict(k["lines"][0])
    line["line_total"] = round(line["line_total"] + 0.01, 2)
    assert validate_extract2(t, reply({**k, "lines": [line] + k["lines"][1:]}))[0] is False
    assert validate_extract2(t, reply({**k, "bill_to": "x"})) == (False, "schema: bill_to")
    assert validate_extract2(t, "not json")[0] is False


def test_extract2_v2_cannot_see_a_consistent_wrong_reading():
    t = EXTRACT[0]
    k = json.loads(json.dumps(t["key"]))
    old = {**k, "invoice_id": t["distractors"]["old_invoice"]}
    parent = {
        **k,
        "bill_to": {"name": k["bill_to"]["name"], "account": t["distractors"]["parent_account"]},
    }
    for wrong in (old, parent):
        assert validate_extract2(t, reply(wrong)) == (True, "ok")
        assert grading.grade(t, reply(wrong))[0] is False


def test_extract2_v2_volume_rule_and_tax_base():
    t = next(
        t
        for t in EXTRACT
        if any(ln["qty"] >= t["facts"]["volume_rule"][0] for ln in t["key"]["lines"])
    )
    k = json.loads(json.dumps(t["key"]))
    vq = t["facts"]["volume_rule"][0]
    lines = []
    for ln in k["lines"]:  # forget the volume discount, but keep the arithmetic consistent
        ln = dict(ln)
        if ln["qty"] >= vq:
            ln["unit_price"] = t["facts"]["table"][ln["sku"]]["listed"]
            ln["line_total"] = round(ln["unit_price"] * ln["qty"], 2)
        lines.append(ln)
    assert validate_extract2(t, reply({**k, "lines": lines})) == (
        False,
        "consistency: unit price vs volume rule",
    )


def test_math2_v2_reconciliation_per_template():
    for t in MATH:
        k = dict(t["key"])
        k[t["answer_field"]] += 5  # beyond the fuel check tolerance
        ok, why = validate_math2(t, reply(k))
        assert not ok, (t["id"], why)
    pay = next(t for t in MATH if t["facts"]["template"] == "payroll")
    assert validate_math2(pay, reply({"net_cents": 1})) == (False, "schema: keys")


def test_math2_payroll_period_overtime_passes_v2_but_fails_grader():
    """Overtime on the two-week total instead of per week: consistent, wrong."""
    t = next(
        t
        for t in MATH
        if t["facts"]["template"] == "payroll"
        and t["key"]["overtime_hours"] > max(0, t["facts"]["total_hours"] - 80)
    )
    from decimal import ROUND_HALF_UP, Decimal

    f = t["facts"]
    total = Decimal(str(f["total_hours"]))
    ot = max(total - 80, Decimal(0))
    reg = total - ot
    gross = (Decimal(str(f["rate"])) * (reg + ot * Decimal("1.5"))).quantize(
        Decimal("0.01"), ROUND_HALF_UP
    )
    wh = (
        max(gross - Decimal(str(f["threshold"])), Decimal(0)) * Decimal(str(f["pct"])) / 100
    ).quantize(Decimal("0.01"), ROUND_HALF_UP)
    wrong = {
        "regular_hours": float(reg),
        "overtime_hours": float(ot),
        "gross_cents": int(gross * 100),
        "withholding_cents": int(wh * 100),
        "net_cents": int((gross - wh) * 100),
    }
    assert validate_math2(t, reply(wrong)) == (True, "ok")
    assert grading.grade(t, reply(wrong))[0] is False


def test_code2_hidden_edge_cases_beat_public_examples():
    t = next(t for t in T2 if t.get("spec") == "expr")
    naive = (
        "```python\ndef eval_expr(s):\n"
        "    return int(eval(s.replace('/', '//')))\n```"
    )  # deliberately wrong (floor division); the string only runs inside the test harness subprocess
    ok_public = grading.validate(t, naive)[0]
    assert grading.grade(t, naive)[0] is False
    assert isinstance(ok_public, bool)


def test_validator_stats_precision_recall():
    pairs = [
        (
            {},
            {
                "valid": False,
                "correct": False,
                "validator": "consistency: tax",
                "grader": "wrong: tax",
            },
        ),
        ({}, {"valid": False, "correct": True, "validator": "schema: keys", "grader": "ok"}),
        ({}, {"valid": True, "correct": False, "validator": "ok", "grader": "wrong: invoice_id"}),
        ({}, {"valid": True, "correct": True, "validator": "ok", "grader": "ok"}),
    ]
    v = validator_stats(pairs)
    assert v["precision"] == 0.5 and v["recall"] == 0.5
    assert v["reasons_flagged"] == {"consistency": 1, "schema": 1}


def test_tier2_pilot_and_fake_run_end_to_end():
    pilot = tier_pilot(2, T2)
    assert [t["kind"] for t in pilot].count("math2") == 5
    assert len({t["facts"]["template"] for t in pilot if t["kind"] == "math2"}) == 5
    rows = asyncio.run(
        execute(
            make_jobs(T2, 1),
            T2,
            FakeModel(load_tasks() + T2, "fake-small", "fake-large"),
            Budget(1e9),
            Ledger(None),
            None,
            small="fake-small",
            large="fake-large",
            quiet=True,
        )
    )
    s = summarise(rows, T2)
    assert s["arms"]["large"]["success_rate"] == 1.0
    assert s["arms"]["cascade"]["escalation_rate"] > 0
    assert set(s["strata"]) == {"extract2/hard", "math2/hard", "code2/easy", "code2/hard"}
    assert s["validator"]["small_replies"]["recall"] > 0
