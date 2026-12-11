"""The workload: 120 tasks, generated from one seed and stored in tasks/tasks.json.

Three kinds, each half easy and half hard:

- `extract`: pull six fields out of an invoice email into JSON. Hard ones add distractors: a
  replaced invoice id, a removed line item, a cc address, a due date moved by N days, a total
  built from subtotal, discount and shipping.
- `math`: word problems with a whole-number answer. Easy ones are one or two steps; hard ones are
  inclusion-exclusion counts, calendar spans, step-wise rounding, modular powers and work rates.
- `code`: a short Python function graded by hidden unit tests in a subprocess (see code_specs.py).

Every task carries its answer key (`key`) and, for code, the public examples the validator may run
and the hidden tests only the grader runs. Nothing in a prompt depends on the arm that runs it.
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from route.code_specs import SPECS

SEED = 2027
ROOT = Path(__file__).resolve().parents[2]
TASKS_FILE = ROOT / "tasks" / "tasks.json"
N_EXTRACT, N_MATH = 45, 45  # code: one task per spec (30)
HIDDEN_RANDOM_CASES = 12

FIRST = ["Asha", "Ben", "Chloe", "Dev", "Elena", "Farid", "Grace", "Hiro", "Ines", "Jonas", "Kofi"]
LAST = ["Patel", "Okafor", "Lindqvist", "Moreau", "Tanaka", "Silva", "Novak", "Reyes", "Mensah"]
COMPANIES = [
    "Northwind Cycles",
    "Bluepeak Analytics",
    "Harbor & Pine Ltd",
    "Quillstone Media",
    "Ferrous Robotics",
    "Larkspur Dental Group",
    "Tidewater Logistics",
    "Orchid Lane Bakery",
    "Summit Ridge Outfitters",
    "Copperleaf Studios",
]
ITEMS = [
    "Annual support plan",
    "Onboarding workshop",
    "API usage tier 2",
    "Extra seat licence",
    "Data migration",
    "Custom report pack",
    "Priority SLA add-on",
    "Hardware token",
]
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

SYSTEM_PROMPT = (
    "You complete tasks for an automated pipeline. Your reply is parsed by a program, so follow "
    "the requested output format exactly and do not add anything the format does not allow."
)

EXTRACT_FORMAT = (
    "Return only a JSON object with exactly these keys:\n"
    '- "invoice_id": string, the id of the invoice this document bills (format INV-12345)\n'
    '- "customer": string, the customer company name exactly as written\n'
    '- "due_date": string, the date payment is now due, as YYYY-MM-DD\n'
    '- "total_usd": number, the amount the customer must pay now, in US dollars\n'
    '- "line_items": integer, the number of line items actually billed\n'
    '- "contact_email": string, the billing contact\'s email address\n'
    "No prose and no code fence: just the JSON object."
)

MATH_FORMAT = (
    "Work it out, then give the final answer as a whole number on the last line, in exactly the "
    "form `ANSWER: <integer>` (digits only, optional leading minus, no units, no commas)."
)


def _date_words(d: date, rng: random.Random) -> str:
    style = rng.randrange(3)
    if style == 0:
        return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
    if style == 1:
        return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
    return f"{MONTHS[d.month - 1][:3]} {d.day} {d.year}"


def _email(first: str, last: str, company: str, rng: random.Random) -> str:
    domain = "".join(ch for ch in company.lower().split()[0] if ch.isalpha()) + ".example"
    local = rng.choice([f"{first}.{last}", f"{first[0]}{last}", f"billing.{last}"]).lower()
    return f"{local}@{domain}"


def make_extract(i: int, rng: random.Random, hard: bool) -> dict[str, Any]:
    company = rng.choice(COMPANIES)
    first, last = rng.choice(FIRST), rng.choice(LAST)
    sender = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    inv = f"INV-{rng.randint(10000, 99999)}"
    email = _email(first, last, company, rng)
    due = date(2027, 1, 1) + timedelta(days=rng.randint(0, 300))
    n_items = rng.randint(2, 6)
    items = rng.sample(ITEMS, n_items)
    prices = [Decimal(rng.randint(2000, 90000)) / 100 for _ in items]
    if not hard:
        total = sum(prices, Decimal(0))
        text = (
            f"From: {email}\nTo: accounts@ourco.example\nSubject: Invoice {inv}\n\n"
            f"Hello,\n\nPlease find attached invoice {inv} for {company}. It covers {n_items} line "
            f"items, and the total due is ${total:,.2f}. Payment is due on {_date_words(due, rng)}.\n\n"
            f"Billing contact: {first} {last} ({email}).\n\nThanks,\n{sender}"
        )
        key = {
            "invoice_id": inv,
            "customer": company,
            "due_date": due.isoformat(),
            "total_usd": float(total),
            "line_items": n_items,
            "contact_email": email,
        }
    else:
        old = f"INV-{rng.randint(10000, 99999)}"
        cc_first, cc_last = rng.choice(FIRST), rng.choice(LAST)
        cc = _email(cc_first, cc_last, "ourco", rng)
        removed_name = rng.choice([x for x in ITEMS if x not in items])
        removed_price = Decimal(rng.randint(2000, 90000)) / 100
        subtotal = sum(prices, Decimal(0))
        pct = rng.choice([5, 10, 15])
        discount = (subtotal * pct / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        shipping = Decimal(rng.choice([0, 1250, 2500, 4999])) / 100
        total = subtotal - discount + shipping
        original_due = due - timedelta(days=rng.choice([7, 10, 14, 21, 30]))
        moved = (due - original_due).days
        lines = [(n, p, False) for n, p in zip(items, prices, strict=True)]
        lines.insert(rng.randrange(len(lines) + 1), (removed_name, removed_price, True))
        bullet = "\n".join(
            f"  - {n}: ${p:,.2f}"
            + ("  (removed at the customer's request; not billed)" if r else "")
            for n, p, r in lines
        )
        text = (
            f"From: {sender.split()[0].lower()}@ourco.example\nTo: {cc}\n"
            f"Subject: Re: corrected invoice for {company}\n\n"
            f"Hi {cc_first},\n\nThis invoice, {inv}, replaces {old}, which went out with an error. "
            f"Customer: {company} (account manager {cc_first} {cc_last}).\n\nLine items:\n{bullet}\n\n"
            f"Subtotal of billed items: ${subtotal:,.2f}. A {pct}% "
            f"loyalty discount of ${discount:,.2f} applies, and shipping is ${shipping:,.2f}. "
            f"The original due date was {_date_words(original_due, rng)}; it has been extended by "
            f"{moved} days.\n\nPlease send the invoice to the billing contact, {first} {last} "
            f"<{email}>, and cc {cc} on any replies.\n\nBest,\n{sender}"
        )
        key = {
            "invoice_id": inv,
            "customer": company,
            "due_date": due.isoformat(),
            "total_usd": float(total),
            "line_items": n_items,
            "contact_email": email,
        }
    prompt = f"Document:\n<<<\n{text}\n>>>\n\n{EXTRACT_FORMAT}"
    return {
        "id": f"extract-{i:03d}",
        "kind": "extract",
        "difficulty": "hard" if hard else "easy",
        "prompt": prompt,
        "document": text,
        "key": key,
    }


def _round_cents(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def make_math(i: int, rng: random.Random, hard: bool) -> dict[str, Any]:
    name = rng.choice(FIRST)
    if not hard:
        kind = (i // 2) % 4
        if kind == 0:
            a, p, b, q = rng.randint(2, 6), rng.randint(3, 15), rng.randint(2, 4), rng.randint(2, 9)
            bill = 100 if a * p + b * q < 100 else 200
            text = (
                f"{name} buys {a} notebooks at ${p} each and {b} pens at ${q} each, and pays with a "
                f"${bill} note. How many dollars of change does {name} get?"
            )
            ans = bill - a * p - b * q
        elif kind == 1:
            v, t = 4 * rng.randint(10, 30), 15 * rng.randint(2, 12)
            text = f"A train travels at a constant {v} km/h for {t} minutes. How many kilometres does it travel?"
            ans = v * t // 60
        elif kind == 2:
            x, n = 5 * rng.randint(1, 19), 20 * rng.randint(3, 60)
            text = f"A warehouse holds {n} boxes. {x}% of them are shipped today. How many boxes are shipped today?"
            ans = x * n // 100
        else:
            while True:
                scores = [rng.randint(55, 98) for _ in range(4)]
                target = rng.randint(70, 90)
                need = 5 * target - sum(scores)
                if 0 <= need <= 100:
                    break
            text = (
                f"{name}'s first four test scores are {', '.join(map(str, scores))}. What score on the "
                f"fifth test makes the average of all five exactly {target}?"
            )
            ans = need
        return _math_task(i, hard, text, ans)

    kind = (i // 2) % 5
    if kind == 0:
        while True:
            n = rng.randint(500, 5000)
            a, b = rng.sample(range(3, 14), 2)
            c = rng.choice([x for x in range(2, 8) if x not in (a, b)])
            if a % c and b % c:  # otherwise the answer collapses
                break
        text = (
            f"How many integers from 1 to {n} inclusive are divisible by {a} or by {b} (or both), but "
            f"are not divisible by {c}?"
        )
        ans = sum(1 for k in range(1, n + 1) if (k % a == 0 or k % b == 0) and k % c != 0)
    elif kind == 1:
        d1 = date(1996, 1, 1) + timedelta(days=rng.randint(0, 40_000))
        d2 = d1 + timedelta(days=rng.randint(200, 2500))
        text = (
            f"How many days are there from {_date_words(d1, rng)} to {_date_words(d2, rng)}, counting "
            f"both the first and the last day? (Gregorian calendar.)"
        )
        ans = (d2 - d1).days + 1
    elif kind == 2:
        p = Decimal(rng.randint(1999, 49999)) / 100
        up, down, tax = (
            rng.choice([12, 15, 18, 22]),
            rng.choice([10, 15, 25, 30]),
            rng.choice([7, 8, 9]),
        )
        x = _round_cents(p * (100 + up) / 100)
        x = _round_cents(x * (100 - down) / 100)
        x = _round_cents(x * (100 + tax) / 100)
        text = (
            f"A jacket costs ${p}. The shop raises the price by {up}%, then a sale takes {down}% off "
            f"the raised price, then {tax}% sales tax is added at the till. After each of the three "
            f"steps the price is rounded to the nearest cent (half a cent rounds up). What is the "
            f"final price in cents?"
        )
        ans = int(x * 100)
    elif kind == 3:
        a, b, m = (
            rng.randint(2, 19),
            rng.randint(50, 600),
            rng.choice([7, 11, 13, 17, 19, 23, 29, 31, 37, 41]),
        )
        if a % m == 0:
            a += 1
        text = f"What is the remainder when {a}^{b} is divided by {m}?"
        ans = pow(a, b, m)
    else:
        while True:
            fa, fb, dc = rng.randint(2, 12), rng.randint(2, 12), rng.randint(3, 20)
            rate = Fraction(1, fa) + Fraction(1, fb) - Fraction(1, dc)
            if rate <= 0:
                continue
            minutes = 60 / rate
            if minutes.denominator == 1:
                break
        text = (
            f"Pipe A alone fills a tank in {fa} hours and pipe B alone fills it in {fb} hours. A drain "
            f"alone empties the full tank in {dc} hours. Starting with the tank empty, all three are "
            f"opened at once. How many minutes until the tank is full?"
        )
        ans = int(minutes)
    return _math_task(i, hard, text, ans)


def _math_task(i: int, hard: bool, text: str, ans: int) -> dict[str, Any]:
    return {
        "id": f"math-{i:03d}",
        "kind": "math",
        "difficulty": "hard" if hard else "easy",
        "prompt": f"{text}\n\n{MATH_FORMAT}",
        "key": ans,
    }


def make_code(i: int, spec_index: int, rng: random.Random) -> dict[str, Any]:
    spec = SPECS[spec_index]
    ref = spec.reference()
    seen: set[str] = set()
    inputs: list[list[Any]] = []
    for args in spec.edges + [spec.gen(rng) for _ in range(HIDDEN_RANDOM_CASES * 3)]:
        k = json.dumps(args)
        if k not in seen:
            seen.add(k)
            inputs.append(args)
        if len(inputs) >= len(spec.edges) + HIDDEN_RANDOM_CASES:
            break

    def expected(args: list[Any]) -> Any:
        try:
            return json.loads(json.dumps(ref(*args)))
        except Exception as err:
            if type(err).__name__ not in spec.raises:
                raise
            return {"__raises__": type(err).__name__}

    cases = [[a, expected(a)] for a in inputs]
    # two plain (non-raising) cases from the random part are shown as public examples
    public = [c for c in cases[len(spec.edges) :] if not isinstance(c[1], dict)][:2]
    examples = "\n".join(
        f"    {spec.fn}({', '.join(repr(x) for x in a)}) == {exp!r}" for a, exp in public
    )
    prompt = (
        f"Write a Python 3.12 function with this signature:\n\n    {spec.signature}\n\n{spec.spec}\n\n"
        f"Examples:\n{examples}\n\nUse only the standard library. Reply with the complete function "
        f"(and any imports it needs) in a single ```python code block."
    )
    return {
        "id": f"code-{i:03d}",
        "kind": "code",
        "difficulty": spec.difficulty,
        "spec": spec.key,
        "fn": spec.fn,
        "prompt": prompt,
        "public_tests": public,
        "hidden_tests": cases,
        "key": None,
    }


def build_tasks(seed: int = SEED) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    tasks: list[dict[str, Any]] = []
    for i in range(N_EXTRACT):
        tasks.append(make_extract(i, rng, hard=i % 2 == 1))
    for i in range(N_MATH):
        tasks.append(make_math(i, rng, hard=i % 2 == 1))
    for i in range(len(SPECS)):
        tasks.append(make_code(i, i, rng))
    return tasks


def write_tasks(path: Path = TASKS_FILE) -> list[dict[str, Any]]:
    tasks = build_tasks()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tasks, indent=1) + "\n")
    return tasks


def load_tasks(path: Path = TASKS_FILE) -> list[dict[str, Any]]:
    return json.loads(path.read_text())
