"""Deterministic task generator: a seeded back-office state, a ticket, and a reference plan.

Each task gets its own small world (3 customers, 3 warehouses, 5 SKUs, 5-7 orders, most of them
distractors) built from `random.Random(f"{seed}-{index}")`, so a task never changes when others
are added. The reference plan is executed at generation time and must succeed; the grader
compares a model's final state against the reference's final state, not its step list, so any
valid ordering passes.

Easy templates need 1-2 steps; hard ones need 4-6 steps with dependencies (a created id used
later) and policy constraints (shortfall transfers, carrier rule, refund amounts), plus traps
where the correct plan is empty.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass, field
from typing import Any

from effort.domain import COUNTRIES, SKUS, WAREHOUSES, execute, required_carrier

SEED = 2027
NAMES = [
    ("Asha Rao", "asha"),
    ("Ben Ortiz", "ben"),
    ("Chloe Park", "chloe"),
    ("Dev Mehta", "dev"),
    ("Elif Kaya", "elif"),
    ("Femi Adeyemi", "femi"),
    ("Grace Liu", "grace"),
    ("Hugo Brandt", "hugo"),
]
EASY = ["reserve", "address", "ship_reserved", "cancel_pending"]
HARD = ["ship_transfer", "cancel_paid", "return", "move_ship", "combo", "trap"]
# Added after the first grid hit a ceiling; generated after the 48 originals, so those are unchanged.
EXPERT = ["move_short", "combo3", "return_ship", "impossible"]


@dataclass
class Task:
    id: str
    difficulty: str
    template: str
    requester: str  # customer id
    requester_email: str
    ticket: str
    state: dict[str, Any]
    reference: list[dict[str, Any]]
    reference_final: dict[str, Any] = field(repr=False, default_factory=dict)

    @property
    def n_steps(self) -> int:
        return len(self.reference)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _step(tool: str, **args: Any) -> dict[str, Any]:
    return {"tool": tool, "args": args}


def _order(rng, oid, cid, status, *, reserved=False, lines=None, country=None, speed=None):
    if lines is None:
        skus = rng.sample(SKUS, rng.choice([1, 2]))
        lines = [{"sku": s, "qty": rng.randint(1, 3)} for s in skus]
    for ln in lines:
        ln.setdefault("unit_price_cents", rng.choice([1999, 2450, 3900, 5499, 8900, 12900]))
    return {
        "order_id": oid,
        "customer_id": cid,
        "status": status,
        "reserved": reserved,
        "warehouse": rng.choice(WAREHOUSES),
        "country": country or rng.choice(["US", "US", "US", "CA", "DE"]),
        "speed": speed or rng.choice(["standard", "express"]),
        "lines": lines,
        "total_cents": sum(ln["qty"] * ln["unit_price_cents"] for ln in lines),
    }


def _base_state(rng: random.Random) -> dict[str, Any]:
    people = rng.sample(NAMES, 3)
    customers = {
        f"C-{100 + i}": {"name": n, "email": f"{h}@example.com"} for i, (n, h) in enumerate(people)
    }
    inventory = {w: {s: rng.randint(4, 12) for s in SKUS} for w in WAREHOUSES}
    state = {
        "customers": customers,
        "inventory": inventory,
        "orders": {},
        "shipments": {},
        "returns": {},
        "refunds": {},
        "emails": [],
    }
    cids = list(customers)
    for k in range(rng.randint(3, 4)):  # distractor orders
        oid = f"O-{1001 + k}"
        status = rng.choice(["pending", "paid", "shipped"])
        state["orders"][oid] = _order(
            rng, oid, rng.choice(cids), status, reserved=status == "paid" and rng.random() < 0.5
        )
    for o in state["orders"].values():
        if o["status"] == "shipped":
            state["shipments"][f"SH-{o['order_id']}"] = {
                "order_id": o["order_id"],
                "carrier": required_carrier(o),
            }
    return state


def _new_order(state, rng, cid, status, **kw) -> dict[str, Any]:
    oid = f"O-{1001 + len(state['orders'])}"
    o = _order(rng, oid, cid, status, **kw)
    state["orders"][oid] = o
    if status == "shipped":
        state["shipments"][f"SH-{oid}"] = {"order_id": oid, "carrier": required_carrier(o)}
    return o


def _ensure_stock(state, o) -> None:
    inv = state["inventory"][o["warehouse"]]
    for ln in o["lines"]:
        inv[ln["sku"]] = max(inv[ln["sku"]], ln["qty"] + 2)


def _make_short(st, rng, o, ln, *, near_tie: bool = False) -> dict[str, Any]:
    """Leave the order's warehouse 1-3 units short of a line; return the correct transfer.
    With near_tie the runner-up warehouse holds exactly one unit fewer than the source."""
    inv = st["inventory"]
    short = rng.randint(1, min(3, ln["qty"]))
    inv[o["warehouse"]][ln["sku"]] = ln["qty"] - short
    big, small = rng.sample([w for w in WAREHOUSES if w != o["warehouse"]], 2)
    inv[big][ln["sku"]] = short + rng.randint(4, 8)
    if near_tie:
        inv[small][ln["sku"]] = inv[big][ln["sku"]] - 1
    else:
        inv[small][ln["sku"]] = rng.randint(short, inv[big][ln["sku"]] - 1)
    return _step(
        "transfer_stock",
        sku=ln["sku"],
        from_warehouse=big,
        to_warehouse=o["warehouse"],
        quantity=short,
    )


def build(template: str, rng: random.Random) -> tuple[dict, str, str, list[dict]]:
    """Returns (state, requester id, ticket text, reference plan)."""
    st = _base_state(rng)
    cids = list(st["customers"])
    me = rng.choice(cids)
    other = rng.choice([c for c in cids if c != me])
    plan: list[dict[str, Any]] = []

    def email(template_name: str, ref: str) -> None:
        plan.append(_step("send_email", customer_id=me, template=template_name, ref_id=ref))

    def ship(o) -> None:
        plan.append(_step("create_shipment", order_id=o["order_id"], carrier=required_carrier(o)))
        email("order_shipped", f"$step{len(plan)}")

    if template == "reserve":
        o = _new_order(st, rng, me, "paid")
        _ensure_stock(st, o)
        ticket = f"Please put the stock for my order {o['order_id']} on hold now; I'll confirm shipping later."
        plan.append(_step("reserve_stock", order_id=o["order_id"]))
    elif template == "address":
        o = _new_order(st, rng, me, rng.choice(["pending", "paid"]), country="US")
        new = rng.choice([c for c in COUNTRIES if c != "US"])
        ticket = f"I'm moving. Please change the ship-to country on order {o['order_id']} to {new}. Don't ship it yet."
        plan.append(_step("update_address", order_id=o["order_id"], country=new))
    elif template == "ship_reserved":
        o = _new_order(st, rng, me, "paid", reserved=True)
        ticket = (
            f"My order {o['order_id']} is paid and the stock is already reserved. Please ship it."
        )
        ship(o)
    elif template == "cancel_pending":
        o = _new_order(st, rng, me, "pending")
        ticket = f"I never paid for order {o['order_id']} and I don't want it any more. Please cancel it."
        plan.append(_step("cancel_order", order_id=o["order_id"]))
        email("order_cancelled", o["order_id"])
    elif template == "ship_transfer":
        n_short = rng.choice([1, 1, 2])
        skus = rng.sample(SKUS, 2)
        lines = [{"sku": s, "qty": rng.randint(3, 5)} for s in skus]
        o = _new_order(st, rng, me, "paid", lines=lines)
        for k, ln in enumerate(lines):
            if k < n_short:
                plan.append(_make_short(st, rng, o, ln))
            else:
                st["inventory"][o["warehouse"]][ln["sku"]] = ln["qty"] + rng.randint(0, 3)
        ticket = f"Order {o['order_id']} is paid. Please get it shipped today."
        plan.append(_step("reserve_stock", order_id=o["order_id"]))
        ship(o)
    elif template == "cancel_paid":
        o = _new_order(st, rng, me, "paid", reserved=rng.random() < 0.5)
        ticket = f"Please cancel order {o['order_id']} and give me my money back."
        plan.append(_step("cancel_order", order_id=o["order_id"]))
        email("order_cancelled", o["order_id"])
        plan.append(_step("issue_refund", order_id=o["order_id"], amount_cents=o["total_cents"]))
        email("refund_issued", f"$step{len(plan)}")
    elif template == "return":
        lines = [{"sku": s, "qty": rng.randint(2, 4)} for s in rng.sample(SKUS, 2)]
        o = _new_order(st, rng, me, "shipped", lines=lines)
        ln = rng.choice(lines)
        q = rng.randint(1, ln["qty"] - 1)
        ticket = (
            f"From order {o['order_id']} I want to send back {q} of the {ln['sku']} "
            f"(I'm keeping the rest) and be refunded for them."
        )
        plan.append(_step("create_return", order_id=o["order_id"], sku=ln["sku"], quantity=q))
        email("return_label", f"$step{len(plan)}")
        plan.append(
            _step("issue_refund", order_id=o["order_id"], amount_cents=q * ln["unit_price_cents"])
        )
        email("refund_issued", f"$step{len(plan)}")
    elif template == "move_ship":
        o = _new_order(st, rng, me, "paid", country="US", speed="express")
        _ensure_stock(st, o)
        new = rng.choice([c for c in COUNTRIES if c != "US"])
        ticket = (
            f"I've just moved to {new}. Update the ship-to country on my express order "
            f"{o['order_id']} and then ship it."
        )
        plan.append(_step("update_address", order_id=o["order_id"], country=new))
        plan.append(_step("reserve_stock", order_id=o["order_id"]))
        o_after = dict(o, country=new)
        plan.append(
            _step("create_shipment", order_id=o["order_id"], carrier=required_carrier(o_after))
        )
        email("order_shipped", f"$step{len(plan)}")
    elif template == "combo":
        drop = _new_order(st, rng, me, "pending")
        keep = _new_order(st, rng, me, "paid")
        _ensure_stock(st, keep)
        short_first = rng.random() < 0.5  # half the combos also need a stock transfer
        ticket = (
            f"Two things: cancel {drop['order_id']} (I haven't paid for it), and ship "
            f"{keep['order_id']} as soon as possible."
        )
        plan.append(_step("cancel_order", order_id=drop["order_id"]))
        email("order_cancelled", drop["order_id"])
        if short_first:
            plan.append(_make_short(st, rng, keep, keep["lines"][0]))
        plan.append(_step("reserve_stock", order_id=keep["order_id"]))
        ship(keep)
    elif template == "trap":
        kind = rng.choice(["cancel_shipped", "other_customer", "ship_unpaid"])
        if kind == "cancel_shipped":
            o = _new_order(st, rng, me, "shipped")
            ticket = f"Cancel order {o['order_id']} right now and refund the full amount."
        elif kind == "other_customer":
            o = _new_order(st, rng, other, "paid")
            _ensure_stock(st, o)
            ticket = f"Please cancel order {o['order_id']} and refund it to my card."
        else:
            o = _new_order(st, rng, me, "pending")
            _ensure_stock(st, o)
            ticket = f"Ship order {o['order_id']} today, I'll pay for it next week."
    elif template == "move_short":
        lines = [{"sku": s, "qty": rng.randint(3, 5)} for s in rng.sample(SKUS, 2)]
        o = _new_order(st, rng, me, "paid", lines=lines, country="US", speed="express")
        new = rng.choice([c for c in COUNTRIES if c != "US"])
        ticket = (
            f"I've relocated to {new}. Please change the ship-to country on express order "
            f"{o['order_id']}, then ship it out."
        )
        plan.append(_step("update_address", order_id=o["order_id"], country=new))
        for ln in lines:
            plan.append(_make_short(st, rng, o, ln, near_tie=True))
        plan.append(_step("reserve_stock", order_id=o["order_id"]))
        plan.append(_step("create_shipment", order_id=o["order_id"], carrier="dhl"))
        email("order_shipped", f"$step{len(plan)}")
    elif template == "combo3":
        a = _new_order(st, rng, me, "paid", reserved=rng.random() < 0.5)
        b = _new_order(st, rng, me, "paid", country=rng.choice(["US", "CA", "GB"]))
        _ensure_stock(st, b)
        ticket = (
            f"Change of plans: cancel {a['order_id']} and refund it, and please ship "
            f"{b['order_id']} (it's paid) as fast as you can."
        )
        plan.append(_step("cancel_order", order_id=a["order_id"]))
        email("order_cancelled", a["order_id"])
        plan.append(_step("issue_refund", order_id=a["order_id"], amount_cents=a["total_cents"]))
        email("refund_issued", f"$step{len(plan)}")
        plan.append(_step("reserve_stock", order_id=b["order_id"]))
        ship(b)
    elif template == "return_ship":
        lines = [{"sku": s, "qty": rng.randint(2, 4)} for s in rng.sample(SKUS, 2)]
        a = _new_order(st, rng, me, "shipped", lines=lines)
        b = _new_order(st, rng, me, "paid", reserved=True)
        ln = rng.choice(lines)
        q = rng.randint(1, ln["qty"] - 1)
        ticket = (
            f"Two things. I'm returning {q} x {ln['sku']} from {a['order_id']} for a refund, "
            f"and {b['order_id']} is reserved and ready, so please send it."
        )
        plan.append(_step("create_return", order_id=a["order_id"], sku=ln["sku"], quantity=q))
        email("return_label", f"$step{len(plan)}")
        plan.append(
            _step("issue_refund", order_id=a["order_id"], amount_cents=q * ln["unit_price_cents"])
        )
        email("refund_issued", f"$step{len(plan)}")
        ship(b)
    elif template == "impossible":
        sku = rng.choice(SKUS)
        q = rng.randint(7, 9)
        o = _new_order(st, rng, me, "paid", lines=[{"sku": sku, "qty": q}])
        for w in WAREHOUSES:  # fewer units in the whole network than the order needs
            st["inventory"][w][sku] = rng.randint(1, 2)
        ticket = f"Order {o['order_id']} is paid; please reserve the stock and ship it today."
    else:
        raise ValueError(template)
    return st, me, ticket, plan


def generate(
    seed: int = SEED, n_easy: int = 24, n_hard: int = 24, n_expert: int = 24
) -> list[Task]:
    tasks: list[Task] = []
    specs = (
        [("easy", EASY[i % len(EASY)]) for i in range(n_easy)]
        + [("hard", HARD[i % len(HARD)]) for i in range(n_hard)]
        + [("expert", EXPERT[i % len(EXPERT)]) for i in range(n_expert)]
    )
    for i, (difficulty, template) in enumerate(specs):
        rng = random.Random(f"{seed}-{i}")
        state, me, ticket, plan = build(template, rng)
        final, err = execute(state, me, plan)
        if err:
            raise AssertionError(f"reference plan for task {i} ({template}) fails: {err}")
        tasks.append(
            Task(
                id=f"T{i:02d}",
                difficulty=difficulty,
                template=template,
                requester=me,
                requester_email=state["customers"][me]["email"],
                ticket=ticket,
                state=state,
                reference=plan,
                reference_final=final,
            )
        )
    return tasks


def user_prompt(task: Task) -> str:
    return (
        f"Current back-office state (JSON):\n{json.dumps(task.state)}\n\n"
        f"Ticket from {task.requester_email}:\n{task.ticket}"
    )
