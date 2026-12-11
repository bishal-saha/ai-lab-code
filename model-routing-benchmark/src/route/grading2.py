"""Tier 2 validators and graders.

The tier 2 validator ("v2") still never reads the answer key. It reads the reply and the task's
`facts`: what the document states outright (rates, rules, the parsed line table, the hours worked).
It checks the schema, then that the reply is internally consistent: line totals are quantity times
unit price, the unit price follows the volume rule, the subtotal sums the lines, tax is the stated
rate on the stated base, the total reconciles; for math, that the intermediate values the reply
reports lead to its final answer by the stated rules; for code, the visible examples.

What it cannot see is a consistent reply built on the wrong reading: a billed backordered line, the
voided invoice id, the parent company's account, per-period overtime instead of per-week, a meter
read without its rollover, a one-way trip. Those pass, and the grader counts them.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from route.grading import grade_code, parse_json_object, validate_code

CENT = Decimal("0.01")


def D(x: Any) -> Decimal:
    return Decimal(str(x))


def r2(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def is_num(x: Any) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool)


def is_int(x: Any) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def money_ok(x: Any) -> bool:
    return is_num(x) and r2(D(x)) == D(x)


EXTRACT2_KEYS = {
    "invoice_id",
    "bill_to",
    "lines",
    "subtotal",
    "shipping",
    "tax",
    "credit",
    "total",
    "due_date",
}


def validate_extract2(task: dict, text: str) -> tuple[bool, str]:
    f = task["facts"]
    obj = parse_json_object(text)
    if obj is None:
        return False, "schema: no JSON object"
    if set(obj) != EXTRACT2_KEYS:
        return False, "schema: keys"
    if not isinstance(obj["invoice_id"], str) or not re.fullmatch(r"INV-\d{5}", obj["invoice_id"]):
        return False, "schema: invoice_id"
    if obj["invoice_id"] not in task["document"]:
        return False, "cross: invoice_id not in document"
    b = obj["bill_to"]
    if (
        not isinstance(b, dict)
        or set(b) != {"name", "account"}
        or not all(isinstance(v, str) for v in b.values())
    ):
        return False, "schema: bill_to"
    if (
        not re.fullmatch(r"ACC-\d{4}", b["account"])
        or b["account"] not in task["document"]
        or b["name"] not in task["document"]
    ):
        return False, "cross: bill_to not in document"
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", obj["due_date"]):
            raise ValueError
        date.fromisoformat(obj["due_date"])
    except (TypeError, ValueError):
        return False, "schema: due_date"
    for k in ("subtotal", "shipping", "tax", "credit", "total"):
        if not money_ok(obj[k]) or obj[k] < 0:
            return False, f"schema: {k}"
    lines = obj["lines"]
    if not isinstance(lines, list) or not lines:
        return False, "schema: lines"
    vol_qty, vol_pct = f["volume_rule"]
    skus = set()
    for ln in lines:
        if not isinstance(ln, dict) or set(ln) != {
            "sku",
            "qty",
            "unit_price",
            "line_total",
            "taxable",
        }:
            return False, "schema: line"
        if (
            not is_int(ln["qty"])
            or not money_ok(ln["unit_price"])
            or not money_ok(ln["line_total"])
            or not isinstance(ln["taxable"], bool)
        ):
            return False, "schema: line types"
        row = f["table"].get(ln["sku"])
        if row is None or ln["sku"] in skus:
            return False, "cross: unknown or repeated sku"
        skus.add(ln["sku"])
        if ln["qty"] != row["qty"]:
            return False, "cross: qty differs from the document"
        listed = D(row["listed"])
        expect_unit = r2(listed * (100 - vol_pct) / 100) if ln["qty"] >= vol_qty else listed
        if D(ln["unit_price"]) != expect_unit:
            return False, "consistency: unit price vs volume rule"
        if D(ln["line_total"]) != r2(D(ln["unit_price"]) * ln["qty"]):
            return False, "consistency: line total"
        if ln["taxable"] != row["taxable"]:
            return False, "cross: taxable flag"
    subtotal = sum((D(ln["line_total"]) for ln in lines), Decimal(0))
    if D(obj["subtotal"]) != subtotal:
        return False, "consistency: subtotal"
    if D(obj["shipping"]) != D(f["shipping"]):
        return False, "cross: shipping"
    base = sum((D(ln["line_total"]) for ln in lines if ln["taxable"]), Decimal(0))
    if f["shipping_taxable"]:
        base += D(f["shipping"])
    if D(obj["tax"]) != r2(base * D(f["tax_rate"]) / 100):
        return False, "consistency: tax"
    if D(obj["total"]) != subtotal + D(obj["shipping"]) + D(obj["tax"]) - D(obj["credit"]):
        return False, "consistency: total"
    return True, "ok"


def grade_extract2(task: dict, text: str) -> tuple[bool, str]:
    obj = parse_json_object(text)
    if obj is None:
        return False, "no JSON object"
    key, wrong = task["key"], []
    for k in ("invoice_id", "due_date"):
        if obj.get(k) != key[k]:
            wrong.append(k)
    b = obj.get("bill_to") if isinstance(obj.get("bill_to"), dict) else {}
    if (
        str(b.get("name", "")).strip().lower() != key["bill_to"]["name"].lower()
        or b.get("account") != key["bill_to"]["account"]
    ):
        wrong.append("bill_to")
    for k in ("subtotal", "shipping", "tax", "credit", "total"):
        if not is_num(obj.get(k)) or abs(obj[k] - key[k]) > 0.005:
            wrong.append(k)

    def norm(lines: Any) -> list:
        try:
            return [
                (
                    x["sku"],
                    x["qty"],
                    round(float(x["unit_price"]), 2),
                    round(float(x["line_total"]), 2),
                    x["taxable"],
                )
                for x in lines
            ]
        except (TypeError, KeyError, ValueError):
            return []

    if norm(obj.get("lines")) != norm(key["lines"]):
        wrong.append("lines")
    return (not wrong), ("ok" if not wrong else "wrong: " + ",".join(wrong))


# --- math2 ----------------------------------------------------------------------------------

MATH2_KEYS = {
    "payroll": {"regular_hours", "overtime_hours", "gross_cents", "withholding_cents", "net_cents"},
    "electric": {"kwh", "energy_cents", "tax_cents", "total_cents"},
    "fuel": {"km", "litres", "cost_cents"},
    "loan": {"total_interest_cents", "balance_cents"},
    "cart": {"subtotal_cents", "promo_cents", "coupon_cents", "tax_cents", "total_cents"},
}
L_PER_GAL = Decimal("3.785411784")


def _cents(x: Decimal) -> int:
    return int(r2(x) * 100)


def validate_math2(task: dict, text: str) -> tuple[bool, str]:
    f = task["facts"]
    t = f["template"]
    obj = parse_json_object(text)
    if obj is None or set(obj) != MATH2_KEYS[t]:
        return False, "schema: keys"
    ints = [k for k in obj if k.endswith("_cents") or k == "kwh"]
    if not all(is_int(obj[k]) for k in ints) or not all(is_num(v) for v in obj.values()):
        return False, "schema: types"
    o = {k: D(v) for k, v in obj.items()}
    if t == "payroll":
        if (
            o["regular_hours"] < 0
            or o["overtime_hours"] < 0
            or o["regular_hours"] + o["overtime_hours"] != D(f["total_hours"])
        ):
            return False, "consistency: hours do not add up to the hours worked"
        gross = r2(D(f["rate"]) * (o["regular_hours"] + o["overtime_hours"] * Decimal("1.5")))
        if o["gross_cents"] != _cents(gross):
            return False, "consistency: gross vs hours"
        wh = r2(max(gross - D(f["threshold"]), Decimal(0)) * D(f["pct"]) / 100)
        if (
            o["withholding_cents"] != _cents(wh)
            or o["net_cents"] != o["gross_cents"] - o["withholding_cents"]
        ):
            return False, "consistency: withholding / net"
    elif t == "electric":
        t1, t2, t3 = (D(x) for x in f["tiers"])
        k = int(o["kwh"])
        if not 0 < k < 100000:
            return False, "schema: kwh range"
        energy = r2(
            (min(k, 500) * t1 + max(0, min(k, 1000) - 500) * t2 + max(0, k - 1000) * t3) / 100
        )
        if o["energy_cents"] != _cents(energy):
            return False, "consistency: energy vs kWh tiers"
        tax = r2(energy * D(f["tax_pct"]) / 100)
        if o["tax_cents"] != _cents(tax) or o["total_cents"] != o["energy_cents"] + o[
            "tax_cents"
        ] + _cents(D(f["fixed"])):
            return False, "consistency: tax / total"
    elif t == "fuel":
        if o["km"] <= 0 or abs(o["km"] * D(f["cons"]) / 100 - o["litres"]) > Decimal("0.02"):
            return False, "consistency: litres vs km"
        if abs(o["litres"] / L_PER_GAL * D(f["price"]) * 100 - o["cost_cents"]) > Decimal("1.5"):
            return False, "consistency: cost vs litres"
    elif t == "loan":
        expect = (
            _cents(D(f["principal"]))
            + o["total_interest_cents"]
            - f["months"] * _cents(D(f["payment"]))
        )
        if o["total_interest_cents"] < 0 or o["balance_cents"] != expect:
            return False, "consistency: balance vs principal + interest - payments"
    elif t == "cart":
        if o["subtotal_cents"] != f["full_price_cents"]:
            return False, "cross: subtotal vs cart"
        merch = o["subtotal_cents"] - _cents(D(f["gift"])) - o["promo_cents"]
        coupon = (
            _cents(Decimal(merch) / 100 * D(f["coupon_pct"]) / 100)
            if merch >= _cents(D(f["min_order"]))
            else 0
        )
        if o["promo_cents"] < 0 or o["coupon_cents"] != coupon:
            return False, "consistency: coupon rule"
        if o["tax_cents"] != _cents(
            Decimal(merch - o["coupon_cents"]) / 100 * D(f["tax_pct"]) / 100
        ):
            return False, "consistency: tax base"
        if (
            o["total_cents"]
            != o["subtotal_cents"] - o["promo_cents"] - o["coupon_cents"] + o["tax_cents"]
        ):
            return False, "consistency: total"
    return True, "ok"


def grade_math2(task: dict, text: str) -> tuple[bool, str]:
    obj = parse_json_object(text)
    field = task["answer_field"]
    if obj is None or field not in obj:
        return False, "no answer"
    got, want = obj[field], task["key"][field]
    ok = is_num(got) and got == want
    return ok, ("ok" if ok else f"got {got}")


VALIDATORS2 = {"extract2": validate_extract2, "math2": validate_math2, "code2": validate_code}
GRADERS2 = {"extract2": grade_extract2, "math2": grade_math2, "code2": grade_code}
