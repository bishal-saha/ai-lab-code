"""Tier 2: a harder workload, built to separate the models. 60 tasks, seed 2028.

- `extract2` (20): a purchase invoice to nested JSON. Lines carry quantities and unit prices; a
  volume discount changes some unit prices; services are tax-exempt; shipping may or may not be
  taxable; one line is backordered and one removed (neither is billed); a store credit may apply
  after tax, next to a credit memo that belongs to a different invoice; the due date comes from the
  payment terms; the bill-to account sits next to a parent company's account.
- `math2` (25, five templates): payroll with weekly overtime, a tiered electricity bill with a
  meter rollover, a round-trip fuel cost with unit conversion, a loan balance with monthly rounding,
  a shopping cart with a 3-for-2 promotion, a conditional coupon and a gift card. Each asks for its
  intermediate values as JSON, so a key-free validator can check that they reconcile.
- `code2` (15): functions with spec-level edge cases (code_specs2.py).

Every task has `facts`: what a key-free validator may know because it is stated in the document
(rates, rules, the parsed line table, the hours worked). Facts never say which lines are billed,
which id or account is the right one, or what the answer is. The answer key is `key`.
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from route.code_specs2 import SPECS2
from route.tasks import COMPANIES, FIRST, LAST, MONTHS, ROOT

SEED2 = 2028
TASKS2_FILE = ROOT / "tasks" / "tasks_tier2.json"
N_EXTRACT2, N_MATH2 = 20, 25
HIDDEN_RANDOM_CASES2 = 15
CENT = Decimal("0.01")

PRODUCTS = [
    ("KX-104", "Trail sensor", True),
    ("KX-210", "Mounting bracket", True),
    ("PW-330", "Battery pack", True),
    ("CB-018", "Shielded cable 5 m", True),
    ("GW-500", "Gateway unit", True),
    ("LB-077", "Label roll", True),
    ("SV-220", "Installation (service, tax-exempt)", False),
    ("SV-310", "Remote configuration (service, tax-exempt)", False),
    ("TR-090", "Operator training (service, tax-exempt)", False),
]


def r2(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def cents(x: Decimal) -> int:
    return int(r2(x) * 100)


def _d(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


EXTRACT2_FORMAT = """Return only a JSON object (no prose, no code fence) with exactly these keys:
- "invoice_id": string, the id of this invoice (INV-12345)
- "bill_to": object {"name": string, "account": string}: the company billed and its account number
- "lines": array of the line items billed on THIS invoice, in document order, each an object
  {"sku": string, "qty": integer, "unit_price": number (after any volume discount, in USD),
   "line_total": number (qty x unit_price, rounded to the cent), "taxable": boolean}
- "subtotal": number, sum of the billed line totals
- "shipping": number
- "tax": number, sales tax on the taxable base, rounded to the cent (half a cent rounds up)
- "credit": number, store credit applied to this invoice (0 if none)
- "total": number, subtotal + shipping + tax - credit: the amount due by the due date (ignore any optional early-payment discount)
- "due_date": string, YYYY-MM-DD
All money values in USD with at most two decimals."""


def make_extract2(i: int, rng: random.Random) -> dict[str, Any]:
    company, parent = rng.sample(COMPANIES, 2)
    account, parent_account = f"ACC-{rng.randint(1000, 9999)}", f"ACC-{rng.randint(1000, 9999)}"
    inv, old = f"INV-{rng.randint(10000, 99999)}", f"INV-{rng.randint(10000, 99999)}"
    first, last = rng.choice(FIRST), rng.choice(LAST)
    products = rng.sample(PRODUCTS, rng.randint(5, 7))
    vol_qty, vol_pct = rng.choice([(10, 5), (12, 8), (20, 10)])
    rows = []
    for sku, desc, taxable in products:
        qty = rng.choice([1, 2, 3, 4, 6, 8, vol_qty, vol_qty + 2, 24, 30])
        listed = Decimal(rng.randint(450, 32000)) / 100
        rows.append(
            {
                "sku": sku,
                "desc": desc,
                "qty": qty,
                "listed": listed,
                "taxable": taxable,
                "status": "billed",
            }
        )
    back, removed = rng.sample(range(len(rows)), 2)
    rows[back]["status"] = "backordered"
    rows[removed]["status"] = "removed"
    tax_rate = Decimal(rng.choice(["6.25", "7.5", "8.25", "8.875", "9.5"]))
    shipping = Decimal(rng.choice([0, 1500, 2495, 3850, 6000])) / 100
    ship_taxable = rng.random() < 0.5
    has_credit = rng.random() < 0.6
    credit = Decimal(rng.randint(1000, 15000)) / 100 if has_credit else Decimal(0)
    memo = Decimal(rng.randint(1000, 15000)) / 100
    inv_date = date(2027, 1, 1) + timedelta(days=rng.randint(0, 330))
    terms = rng.choice([15, 30, 45, 60])
    due = inv_date + timedelta(days=terms)

    def unit(r: dict) -> Decimal:
        return r2(r["listed"] * (100 - vol_pct) / 100) if r["qty"] >= vol_qty else r["listed"]

    lines = []
    for r in rows:
        if r["status"] != "billed":
            continue
        u = unit(r)
        lines.append(
            {
                "sku": r["sku"],
                "qty": r["qty"],
                "unit_price": float(u),
                "line_total": float(r2(u * r["qty"])),
                "taxable": r["taxable"],
            }
        )
    subtotal = sum((Decimal(str(x["line_total"])) for x in lines), Decimal(0))
    base = sum((Decimal(str(x["line_total"])) for x in lines if x["taxable"]), Decimal(0))
    if ship_taxable:
        base += shipping
    tax = r2(base * tax_rate / 100)
    total = subtotal + shipping + tax - credit

    table = "\n".join(
        f"  {r['sku']:7} {r['desc']:44} qty {r['qty']:>3}   ${r['listed']:>8,.2f} each"
        + {
            "billed": "",
            "backordered": "   BACKORDERED: ships and is invoiced separately later",
            "removed": "   REMOVED at the customer's request: not billed",
        }[r["status"]]
        for r in rows
    )
    credit_text = (
        f"A store credit of ${credit:,.2f} is applied to this invoice after tax."
        if has_credit
        else "No store credit applies to this invoice."
    )
    text = (
        f"PURCHASE INVOICE {inv}  (replaces {old}, voided: wrong ship-to address)\n"
        f"Invoice date: {_d(inv_date)}. Terms: Net {terms} (2% discount if paid within 10 days, optional).\n"
        f"Bill to: {company}, account {account}, a subsidiary of {parent} (parent account {parent_account}).\n"
        f"Billing contact: {first} {last}.\n\n"
        f"Items (listed unit prices before any volume discount):\n{table}\n\n"
        f"Volume discount: any line with a quantity of {vol_qty} or more gets {vol_pct}% off its unit price "
        f"(the discounted unit price is rounded to the cent).\n"
        f"Shipping: ${shipping:,.2f}. Shipping is {'taxable' if ship_taxable else 'not taxable'} in the "
        f"destination state.\n"
        f"Sales tax: {tax_rate}% on taxable goods{' and shipping' if ship_taxable else ''}; services are exempt.\n"
        f"{credit_text} Note: credit memo CM-{rng.randint(100, 999)} for ${memo:,.2f} was already applied to "
        f"{old} and does not carry over.\n"
    )
    return {
        "id": f"extract2-{i:03d}",
        "tier": 2,
        "kind": "extract2",
        "difficulty": "hard",
        "prompt": f"Document:\n<<<\n{text}>>>\n\n{EXTRACT2_FORMAT}",
        "document": text,
        "facts": {
            "table": {
                r["sku"]: {"qty": r["qty"], "listed": float(r["listed"]), "taxable": r["taxable"]}
                for r in rows
            },
            "volume_rule": [vol_qty, vol_pct],
            "tax_rate": float(tax_rate),
            "shipping": float(shipping),
            "shipping_taxable": ship_taxable,
        },
        "key": {
            "invoice_id": inv,
            "bill_to": {"name": company, "account": account},
            "lines": lines,
            "subtotal": float(subtotal),
            "shipping": float(shipping),
            "tax": float(tax),
            "credit": float(credit),
            "total": float(total),
            "due_date": due.isoformat(),
        },
        "distractors": {"old_invoice": old, "parent_account": parent_account, "memo": float(memo)},
    }


def _json_format(fields: list[tuple[str, str]]) -> str:
    body = "\n".join(f'- "{k}": {v}' for k, v in fields)
    return (
        f"Reply with only a JSON object (no prose, no code fence) with exactly these keys:\n{body}"
    )


def math_payroll(rng: random.Random) -> tuple[str, dict, dict, str]:
    rate = Decimal(rng.randint(1800, 4500)) / 100
    choices = [
        Decimal(x) for x in ("6", "7.5", "8", "8.25", "8.5", "9", "9.75", "10", "10.5", "11")
    ]
    weeks = [[rng.choice(choices) for _ in range(rng.choice([5, 5, 6]))] for _ in range(2)]
    if rng.random() < 0.7:  # make one week heavy and one light, so per-week overtime matters
        weeks[0] = [d + Decimal("1.25") for d in weeks[0]]
        weeks[1] = weeks[1][:4]
    threshold, pct = Decimal(rng.choice([800, 1000, 1200])), Decimal(rng.choice([10, 12, 15]))
    reg = sum((min(sum(w), Decimal(40)) for w in weeks), Decimal(0))
    ot = sum((max(sum(w) - 40, Decimal(0)) for w in weeks), Decimal(0))
    gross = r2(rate * (reg + ot * Decimal("1.5")))
    wh = r2(max(gross - threshold, Decimal(0)) * pct / 100)
    name = rng.choice(FIRST)
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    shown = "; ".join(
        f"week {k + 1}: " + ", ".join(f"{day_names[j]} {h}h" for j, h in enumerate(w))
        for k, w in enumerate(weeks)
    )
    text = (
        f"{name} is paid ${rate} per hour. Hours worked over a two-week pay period: {shown}. Hours above "
        f"40 in a single week (Monday to Saturday) are overtime, paid at 1.5 times the hourly rate; overtime "
        f"is worked out for each week separately. Gross pay is rounded to the cent. Withholding is {pct}% of "
        f"the part of gross pay above ${threshold} for the pay period, rounded to the cent (half a cent "
        f"rounds up). Net pay is gross minus withholding."
    )
    fmt = _json_format(
        [
            ("regular_hours", "number, total non-overtime hours in the period"),
            ("overtime_hours", "number, total overtime hours in the period"),
            ("gross_cents", "integer"),
            ("withholding_cents", "integer"),
            ("net_cents", "integer"),
        ]
    )
    key = {
        "regular_hours": float(reg),
        "overtime_hours": float(ot),
        "gross_cents": cents(gross),
        "withholding_cents": cents(wh),
        "net_cents": cents(gross - wh),
    }
    facts = {
        "template": "payroll",
        "rate": float(rate),
        "total_hours": float(reg + ot),
        "threshold": float(threshold),
        "pct": float(pct),
    }
    return f"{text}\n\n{fmt}", key, facts, "net_cents"


def math_electric(rng: random.Random) -> tuple[str, dict, dict, str]:
    kwh = rng.randint(380, 1900)
    prev = rng.randint(99000, 99950) if rng.random() < 0.6 else rng.randint(10000, 90000)
    cur = (prev + kwh) % 100000
    t1, t2 = (
        Decimal(rng.choice(["10.8", "11.2", "12.05"])),
        Decimal(rng.choice(["13.4", "14.15", "15.6"])),
    )
    t3, fixed = (
        Decimal(rng.choice(["17.25", "18.9", "21.3"])),
        Decimal(rng.choice(["9.50", "12.00", "14.75"])),
    )
    tax_pct = Decimal(rng.choice(["5", "6", "7.25"]))
    energy_c = min(kwh, 500) * t1 + max(0, min(kwh, 1000) - 500) * t2 + max(0, kwh - 1000) * t3
    energy = r2(energy_c / 100)
    tax = r2(energy * tax_pct / 100)
    total = energy + fixed + tax
    text = (
        f"An electricity meter has five digits and rolls over from 99999 to 00000. Last month it read "
        f"{prev:05d}; this month it reads {cur:05d} (the meter turned at most once). Energy is billed in "
        f"tiers: the first 500 kWh at {t1} cents per kWh, the next 500 kWh at {t2} cents, and every kWh "
        f"above 1,000 at {t3} cents. The energy charge is rounded to the cent. A fixed service charge of "
        f"${fixed} is added. A {tax_pct}% utility tax applies to the energy charge only (not the fixed "
        f"charge), rounded to the cent (half a cent rounds up). Last year's bill for the same month was for "
        f"{rng.randint(300, 1500)} kWh."
    )
    fmt = _json_format(
        [
            ("kwh", "integer, energy used this month"),
            ("energy_cents", "integer"),
            ("tax_cents", "integer"),
            ("total_cents", "integer, the amount billed"),
        ]
    )
    key = {
        "kwh": kwh,
        "energy_cents": cents(energy),
        "tax_cents": cents(tax),
        "total_cents": cents(total),
    }
    facts = {
        "template": "electric",
        "tiers": [float(t1), float(t2), float(t3)],
        "fixed": float(fixed),
        "tax_pct": float(tax_pct),
    }
    return f"{text}\n\n{fmt}", key, facts, "total_cents"


L_PER_GAL, KM_PER_MI = Decimal("3.785411784"), Decimal("1.609344")


def math_fuel(rng: random.Random) -> tuple[str, dict, dict, str]:
    miles = Decimal(rng.randint(800, 4200)) / 10
    cons = Decimal(rng.randint(48, 112)) / 10
    price = Decimal(rng.randint(2899, 5299)) / 1000
    km = miles * 2 * KM_PER_MI
    litres = km * cons / 100
    cost = litres / L_PER_GAL * price
    text = (
        f"A van drives from the depot to a customer {miles} miles away and back again by the same road. "
        f"It uses {cons} litres of fuel per 100 km. Fuel costs ${price} per US gallon. Use 1 mile = "
        f"1.609344 km and 1 US gallon = 3.785411784 litres. Do not round until the end: the fuel cost is "
        f"rounded once, to the cent (half a cent rounds up)."
    )
    fmt = _json_format(
        [
            ("km", "number, total distance driven in km, to one decimal place"),
            ("litres", "number, fuel used, to two decimal places"),
            ("cost_cents", "integer, the fuel cost"),
        ]
    )
    key = {
        "km": float(km.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
        "litres": float(litres.quantize(CENT, rounding=ROUND_HALF_UP)),
        "cost_cents": cents(cost),
    }
    facts = {"template": "fuel", "cons": float(cons), "price": float(price)}
    return f"{text}\n\n{fmt}", key, facts, "cost_cents"


def math_loan(rng: random.Random) -> tuple[str, dict, dict, str]:
    p = Decimal(rng.randint(500, 3000)) * 10
    apr = Decimal(rng.choice(["5.4", "6.9", "7.25", "8.75", "11.5"]))
    pay = r2(p / Decimal(rng.randint(24, 60)) + p * apr / 1200)
    n = rng.randint(4, 9)
    bal, interest = p, Decimal(0)
    for _ in range(n):
        i_m = r2(bal * apr / 1200)
        interest += i_m
        bal = bal + i_m - pay
    text = (
        f"A loan of ${p:,} has an annual interest rate of {apr}%. Each month, interest equal to the "
        f"current balance times {apr}%/12 is added, rounded to the cent (half a cent rounds up); then the "
        f"fixed monthly payment of ${pay} is subtracted. The first interest charge is at the end of month 1. "
        f"What is the balance after the payment in month {n}?"
    )
    fmt = _json_format(
        [
            ("total_interest_cents", "integer, interest charged over the months"),
            ("balance_cents", "integer, the balance after the month's payment"),
        ]
    )
    key = {"total_interest_cents": cents(interest), "balance_cents": cents(bal)}
    facts = {"template": "loan", "principal": float(p), "payment": float(pay), "months": n}
    return f"{text}\n\n{fmt}", key, facts, "balance_cents"


def math_cart(rng: random.Random) -> tuple[str, dict, dict, str]:
    socks_q, socks_p = rng.randint(2, 11), Decimal(rng.choice([499, 650, 899])) / 100
    items = [("pairs of socks", socks_q, socks_p)]
    for name in rng.sample(["hiking poles", "a water filter", "rain jackets", "headlamps"], 2):
        items.append((name, rng.randint(1, 3), Decimal(rng.randint(1500, 9000)) / 100))
    gift = Decimal(rng.choice([0, 25, 50]))
    min_order, coupon_pct, tax_pct = (
        Decimal(rng.choice([75, 100, 150])),
        Decimal(rng.choice([10, 15, 20])),
        Decimal(rng.choice([6, 7, 8.5])),
    )
    subtotal = sum((q * pr for _, q, pr in items), Decimal(0)) + gift
    promo = (socks_q // 3) * socks_p
    coupon_base = subtotal - gift - promo
    coupon = r2(coupon_base * coupon_pct / 100) if coupon_base >= min_order else Decimal(0)
    tax = r2((subtotal - gift - promo - coupon) * tax_pct / 100)
    total = subtotal - promo - coupon + tax
    lines = "; ".join(f"{q} {n} at ${pr} each" for n, q, pr in items)
    gift_text = f" and a ${gift} gift card" if gift else ""
    text = (
        f"A cart holds {lines}{gift_text}. Socks are 3-for-2: for every three pairs, one pair is free. "
        f"After that, a {coupon_pct}% coupon applies to the merchandise (gift cards excluded) if the "
        f"merchandise after the socks promotion comes to at least ${min_order}; the coupon is rounded to "
        f"the cent. Sales tax of {tax_pct}% applies to the merchandise after both discounts (gift cards are "
        f"not taxed), rounded to the cent (half a cent rounds up)."
    )
    fmt = _json_format(
        [
            ("subtotal_cents", "integer, everything in the cart at full price, gift card included"),
            ("promo_cents", "integer, the socks discount"),
            ("coupon_cents", "integer"),
            ("tax_cents", "integer"),
            ("total_cents", "integer, the amount paid"),
        ]
    )
    key = {
        "subtotal_cents": cents(subtotal),
        "promo_cents": cents(promo),
        "coupon_cents": cents(coupon),
        "tax_cents": cents(tax),
        "total_cents": cents(total),
    }
    facts = {
        "template": "cart",
        "gift": float(gift),
        "min_order": float(min_order),
        "coupon_pct": float(coupon_pct),
        "tax_pct": float(tax_pct),
        "full_price_cents": cents(subtotal),
    }
    return f"{text}\n\n{fmt}", key, facts, "total_cents"


MATH2_TEMPLATES = [math_payroll, math_electric, math_fuel, math_loan, math_cart]


def make_math2(i: int, rng: random.Random) -> dict[str, Any]:
    prompt, key, facts, answer_field = MATH2_TEMPLATES[i % len(MATH2_TEMPLATES)](rng)
    return {
        "id": f"math2-{i:03d}",
        "tier": 2,
        "kind": "math2",
        "difficulty": "hard",
        "prompt": prompt,
        "facts": facts,
        "answer_field": answer_field,
        "key": key,
    }


def make_code2(i: int, rng: random.Random) -> dict[str, Any]:
    spec = SPECS2[i]
    ref = spec.reference()
    seen: set[str] = set()
    inputs: list[list[Any]] = []
    for args in spec.edges + [spec.gen(rng) for _ in range(HIDDEN_RANDOM_CASES2 * 4)]:
        k = json.dumps(args)
        if k in seen:
            continue
        try:
            ref(*args)
        except ZeroDivisionError:
            continue  # the spec promises no division by zero
        except Exception:
            pass
        seen.add(k)
        inputs.append(args)
        if len(inputs) >= len(spec.edges) + HIDDEN_RANDOM_CASES2:
            break

    def expected(args: list[Any]) -> Any:
        try:
            return json.loads(json.dumps(ref(*args)))
        except Exception as err:
            if type(err).__name__ not in spec.raises:
                raise
            return {"__raises__": type(err).__name__}

    cases = [[a, expected(a)] for a in inputs]
    public = [
        c for c in cases[len(spec.edges) :] if not (isinstance(c[1], dict) and "__raises__" in c[1])
    ][:3]
    examples = "\n".join(
        f"    {spec.fn}({', '.join(repr(x) for x in a)}) == {exp!r}" for a, exp in public
    )
    prompt = (
        f"Write a Python 3.12 function with this signature:\n\n    {spec.signature}\n\n{spec.spec}\n\n"
        f"Examples:\n{examples}\n\nUse only the standard library. Reply with the complete function "
        f"(and any imports it needs) in a single ```python code block."
    )
    return {
        "id": f"code2-{i:03d}",
        "tier": 2,
        "kind": "code2",
        "difficulty": spec.difficulty,
        "spec": spec.key,
        "fn": spec.fn,
        "prompt": prompt,
        "public_tests": public,
        "hidden_tests": cases,
        "key": None,
    }


def build_tasks2(seed: int = SEED2) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    tasks = [make_extract2(i, rng) for i in range(N_EXTRACT2)]
    tasks += [make_math2(i, rng) for i in range(N_MATH2)]
    tasks += [make_code2(i, rng) for i in range(len(SPECS2))]
    return tasks


def write_tasks2(path: Path = TASKS2_FILE) -> list[dict[str, Any]]:
    tasks = build_tasks2()
    path.write_text(json.dumps(tasks, indent=1) + "\n")
    return tasks


def load_tasks2(path: Path = TASKS2_FILE) -> list[dict[str, Any]]:
    return json.loads(path.read_text())
