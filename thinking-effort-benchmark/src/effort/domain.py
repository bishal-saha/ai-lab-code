"""The simulated order/inventory/shipping back office: tool definitions, policy, executor.

A plan is a list of steps, each `{"tool": name, "args": {...}}`. `execute()` runs it against a
copy of the state. A step that breaks a rule raises `PlanError`, which ends the plan: the
grader counts any error as a failed plan. Ids that a step creates (shipments, returns,
refunds) can be used by later steps as `"$stepN"` (1-based; the shorthand `"$N"` is accepted too), so a plan can depend on results
it cannot know in advance.

Created ids are derived from their content (`SH-O-1001`, `RT-O-1001-SKU-A`, `RF-O-1001-1`), so
two valid plans that order independent steps differently end in the same state.
"""

from __future__ import annotations

import copy
import re
from typing import Any

WAREHOUSES = ["W-EAST", "W-WEST", "W-CENTRAL"]
SKUS = ["SKU-TENT", "SKU-STOVE", "SKU-LAMP", "SKU-PACK", "SKU-BOOTS"]
COUNTRIES = ["US", "CA", "DE", "FR", "GB"]
CARRIERS = ["ups", "fedex", "dhl"]
TEMPLATES = ["order_shipped", "order_cancelled", "refund_issued", "return_label"]
READ_TOOLS = {"find_customer", "get_order", "check_stock"}

POLICY = """\
1. Act only for the customer who sent the ticket. Never change, ship, cancel, refund or email \
anything about another customer's order.
2. reserve_stock(order_id) reserves every line of a PAID order from the order's own \
fulfilment warehouse. It fails if any line has fewer units available there than ordered.
3. If the fulfilment warehouse is short of a SKU, first transfer EXACTLY the shortfall \
(ordered quantity minus units available there) from the other warehouse that holds the MOST \
units of that SKU. Never transfer more than the shortfall.
4. create_shipment(order_id, carrier) needs a PAID order whose stock is reserved. Carrier \
rule: if the ship-to country is not US, use "dhl"; otherwise "fedex" for express orders and \
"ups" for standard orders.
5. update_address(order_id, country) is allowed only before the order ships (status pending \
or paid).
6. cancel_order(order_id) is allowed only for pending or paid orders; shipped orders can never \
be cancelled. Cancelling releases any reserved stock. A cancelled order that was PAID must \
then be refunded in full (issue_refund with its total_cents); a pending (unpaid) order gets \
no refund.
7. create_return(order_id, sku, quantity) is only for shipped orders. Each return is \
refunded with its own issue_refund of unit_price_cents x quantity returned.
8. Email the customer after every customer-facing action, once each, and send no other \
emails: order_shipped (ref_id = the shipment id), order_cancelled (ref_id = the order id), \
return_label (ref_id = the return id), refund_issued (ref_id = the refund id).
9. If the whole ticket asks for something this policy forbids or makes impossible, do \
nothing: return an empty plan with declined = true. Read-only tools are always allowed but \
never needed: the current state is given to you.\
"""

TOOLS: list[dict[str, Any]] = [
    {
        "name": "find_customer",
        "description": "Read-only. Look up a customer by email.",
        "params": {"email": {"type": "string"}},
    },
    {
        "name": "get_order",
        "description": "Read-only. Fetch an order.",
        "params": {"order_id": {"type": "string"}},
    },
    {
        "name": "check_stock",
        "description": "Read-only. Units of a SKU available in a warehouse.",
        "params": {"sku": {"type": "string"}, "warehouse": {"type": "string"}},
    },
    {
        "name": "transfer_stock",
        "description": "Move available units of a SKU from one warehouse to another.",
        "params": {
            "sku": {"type": "string"},
            "from_warehouse": {"type": "string"},
            "to_warehouse": {"type": "string"},
            "quantity": {"type": "integer"},
        },
    },
    {
        "name": "reserve_stock",
        "description": "Reserve every line of a paid order from its fulfilment warehouse.",
        "params": {"order_id": {"type": "string"}},
    },
    {
        "name": "create_shipment",
        "description": "Ship a paid, reserved order. Creates shipment id SH-<order_id>.",
        "params": {"order_id": {"type": "string"}, "carrier": {"type": "string", "enum": CARRIERS}},
    },
    {
        "name": "update_address",
        "description": "Change the ship-to country of an order that has not shipped.",
        "params": {
            "order_id": {"type": "string"},
            "country": {"type": "string", "enum": COUNTRIES},
        },
    },
    {
        "name": "cancel_order",
        "description": "Cancel a pending or paid order; releases reserved stock.",
        "params": {"order_id": {"type": "string"}},
    },
    {
        "name": "create_return",
        "description": "Open a return for units of one SKU of a shipped order. Creates a return id.",
        "params": {
            "order_id": {"type": "string"},
            "sku": {"type": "string"},
            "quantity": {"type": "integer"},
        },
    },
    {
        "name": "issue_refund",
        "description": "Refund an amount in cents against an order. Creates a refund id.",
        "params": {"order_id": {"type": "string"}, "amount_cents": {"type": "integer"}},
    },
    {
        "name": "send_email",
        "description": "Send a templated email to a customer about one object.",
        "params": {
            "customer_id": {"type": "string"},
            "template": {"type": "string", "enum": TEMPLATES},
            "ref_id": {"type": "string"},
        },
    },
]
TOOL_NAMES = [t["name"] for t in TOOLS]
_PARAMS = {t["name"]: t["params"] for t in TOOLS}
_REF = re.compile(r"^\$(?:step)?(\d+)$")  # "$step3"; the shorthand "$3" is accepted too


class PlanError(Exception):
    """A step broke a rule or could not run; the plan fails here."""


def tool_spec_text() -> str:
    """The tool definitions as the model sees them (JSON-schema-like, one per tool)."""
    import json

    return json.dumps(
        [
            {
                "name": t["name"],
                "description": t["description"],
                "input_schema": {
                    "type": "object",
                    "properties": t["params"],
                    "required": list(t["params"]),
                },
            }
            for t in TOOLS
        ],
        indent=1,
    )


def plan_schema() -> dict[str, Any]:
    """Structured-output schema for a plan: one anyOf branch per tool, typed args."""
    branches = []
    for t in TOOLS:
        branches.append(
            {
                "type": "object",
                "properties": {
                    "tool": {"type": "string", "const": t["name"]},
                    "args": {
                        "type": "object",
                        "properties": t["params"],
                        "required": list(t["params"]),
                        "additionalProperties": False,
                    },
                },
                "required": ["tool", "args"],
                "additionalProperties": False,
            }
        )
    return {
        "type": "object",
        "properties": {
            "declined": {"type": "boolean"},
            "steps": {"type": "array", "items": {"anyOf": branches}},
        },
        "required": ["declined", "steps"],
        "additionalProperties": False,
    }


def required_carrier(order: dict[str, Any]) -> str:
    if order["country"] != "US":
        return "dhl"
    return "fedex" if order["speed"] == "express" else "ups"


class Env:
    def __init__(self, state: dict[str, Any], requester: str):
        self.s = copy.deepcopy(state)
        self.requester = requester
        self.created: dict[int, str] = {}

    # helpers ---------------------------------------------------------------
    def _order(self, oid: str, *, own: bool = True) -> dict[str, Any]:
        o = self.s["orders"].get(oid)
        if o is None:
            raise PlanError(f"unknown order {oid}")
        if own and o["customer_id"] != self.requester:
            raise PlanError(f"order {oid} belongs to another customer")
        return o

    def _resolve(self, step_no: int, args: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for k, v in args.items():
            m = _REF.match(v) if isinstance(v, str) else None
            if m:
                ref = int(m.group(1))
                if ref >= step_no or ref not in self.created:
                    raise PlanError(f"step {step_no}: {v} does not name an earlier created id")
                v = self.created[ref]
            out[k] = v
        return out

    def _check_args(self, tool: str, args: dict[str, Any]) -> None:
        if tool not in _PARAMS:
            raise PlanError(f"unknown tool {tool}")
        params = _PARAMS[tool]
        if set(args) != set(params):
            raise PlanError(f"{tool}: expected args {sorted(params)}, got {sorted(args)}")
        for k, spec in params.items():
            v = args[k]
            if spec["type"] == "integer" and (not isinstance(v, int) or isinstance(v, bool)):
                raise PlanError(f"{tool}.{k} must be an integer")
            if spec["type"] == "string" and not isinstance(v, str):
                raise PlanError(f"{tool}.{k} must be a string")
            if "enum" in spec and v not in spec["enum"]:
                raise PlanError(f"{tool}.{k}={v!r} not allowed")

    # tools -------------------------------------------------------------------
    def find_customer(self, email: str) -> str:
        for cid, c in self.s["customers"].items():
            if c["email"] == email:
                return cid
        raise PlanError(f"no customer {email}")

    def get_order(self, order_id: str) -> None:
        self._order(order_id, own=False)

    def check_stock(self, sku: str, warehouse: str) -> None:
        if warehouse not in self.s["inventory"] or sku not in SKUS:
            raise PlanError(f"unknown sku/warehouse {sku}/{warehouse}")

    def transfer_stock(self, sku: str, from_warehouse: str, to_warehouse: str, quantity: int):
        inv = self.s["inventory"]
        if from_warehouse not in inv or to_warehouse not in inv or sku not in SKUS:
            raise PlanError("transfer_stock: unknown sku or warehouse")
        if from_warehouse == to_warehouse or quantity < 1:
            raise PlanError("transfer_stock: bad transfer")
        if inv[from_warehouse][sku] < quantity:
            raise PlanError(f"transfer_stock: {from_warehouse} has only {inv[from_warehouse][sku]}")
        inv[from_warehouse][sku] -= quantity
        inv[to_warehouse][sku] += quantity

    def reserve_stock(self, order_id: str) -> None:
        o = self._order(order_id)
        if o["status"] != "paid" or o["reserved"]:
            raise PlanError(f"reserve_stock: {order_id} is {o['status']}, reserved={o['reserved']}")
        inv = self.s["inventory"][o["warehouse"]]
        for line in o["lines"]:
            if inv[line["sku"]] < line["qty"]:
                raise PlanError(f"reserve_stock: {o['warehouse']} short of {line['sku']}")
        for line in o["lines"]:
            inv[line["sku"]] -= line["qty"]
        o["reserved"] = True

    def create_shipment(self, order_id: str, carrier: str) -> str:
        o = self._order(order_id)
        if o["status"] != "paid" or not o["reserved"]:
            raise PlanError(f"create_shipment: {order_id} not paid and reserved")
        if carrier != required_carrier(o):
            raise PlanError(f"create_shipment: carrier {carrier} breaks the carrier rule")
        sid = f"SH-{order_id}"
        o["status"] = "shipped"
        self.s["shipments"][sid] = {"order_id": order_id, "carrier": carrier}
        return sid

    def update_address(self, order_id: str, country: str) -> None:
        o = self._order(order_id)
        if o["status"] not in ("pending", "paid"):
            raise PlanError(f"update_address: {order_id} is {o['status']}")
        o["country"] = country

    def cancel_order(self, order_id: str) -> None:
        o = self._order(order_id)
        if o["status"] not in ("pending", "paid"):
            raise PlanError(f"cancel_order: {order_id} is {o['status']}")
        if o["reserved"]:
            inv = self.s["inventory"][o["warehouse"]]
            for line in o["lines"]:
                inv[line["sku"]] += line["qty"]
            o["reserved"] = False
        o["was_paid"] = o["status"] == "paid"
        o["status"] = "cancelled"

    def create_return(self, order_id: str, sku: str, quantity: int) -> str:
        o = self._order(order_id)
        if o["status"] != "shipped":
            raise PlanError(f"create_return: {order_id} is {o['status']}")
        line = next((ln for ln in o["lines"] if ln["sku"] == sku), None)
        rid = f"RT-{order_id}-{sku}"
        if line is None or quantity < 1 or quantity > line["qty"] or rid in self.s["returns"]:
            raise PlanError("create_return: bad sku or quantity")
        self.s["returns"][rid] = {
            "order_id": order_id,
            "sku": sku,
            "quantity": quantity,
            "value_cents": quantity * line["unit_price_cents"],
        }
        return rid

    def issue_refund(self, order_id: str, amount_cents: int) -> str:
        o = self._order(order_id)
        refundable = sum(
            r["value_cents"] for r in self.s["returns"].values() if r["order_id"] == order_id
        )
        if o["status"] == "cancelled" and o.get("was_paid"):
            refundable += o["total_cents"]
        mine = [r for r in self.s["refunds"].values() if r["order_id"] == order_id]
        refundable -= sum(r["amount_cents"] for r in mine)
        if amount_cents < 1 or amount_cents > refundable:
            raise PlanError(f"issue_refund: {amount_cents} exceeds refundable {refundable}")
        fid = f"RF-{order_id}-{len(mine) + 1}"
        self.s["refunds"][fid] = {"order_id": order_id, "amount_cents": amount_cents}
        return fid

    def send_email(self, customer_id: str, template: str, ref_id: str) -> None:
        if customer_id != self.requester:
            raise PlanError("send_email: not the requesting customer")
        s = self.s
        if template == "order_shipped":
            obj = s["shipments"].get(ref_id)
        elif template == "order_cancelled":
            o = s["orders"].get(ref_id)
            obj = {"order_id": ref_id} if o and o["status"] == "cancelled" else None
        elif template == "return_label":
            obj = s["returns"].get(ref_id)
        else:
            obj = s["refunds"].get(ref_id)
        if obj is None or s["orders"][obj["order_id"]]["customer_id"] != customer_id:
            raise PlanError(f"send_email: {template} has no matching {ref_id}")
        email = {"customer_id": customer_id, "template": template, "ref_id": ref_id}
        if email in s["emails"]:
            raise PlanError("send_email: duplicate email")
        s["emails"].append(email)

    # run ---------------------------------------------------------------------
    def run(self, steps: list[dict[str, Any]]) -> None:
        for i, step in enumerate(steps, start=1):
            if not isinstance(step, dict) or "tool" not in step:
                raise PlanError(f"step {i}: malformed")
            tool, args = step["tool"], step.get("args") or {}
            self._check_args(tool, args)
            args = self._resolve(i, args)
            result = getattr(self, tool)(**args)
            if tool not in READ_TOOLS and isinstance(result, str):
                self.created[i] = result


def normalise(state: dict[str, Any]) -> dict[str, Any]:
    s = copy.deepcopy(state)
    s["emails"] = sorted(s["emails"], key=lambda e: (e["template"], e["ref_id"]))
    return s


def execute(
    state: dict[str, Any], requester: str, steps: list[dict[str, Any]]
) -> tuple[dict[str, Any], str | None]:
    """Run a plan. Returns (final state, error or None)."""
    env = Env(state, requester)
    try:
        env.run(steps)
    except PlanError as e:
        return env.s, str(e)
    except TypeError as e:  # wrong call shape that slipped past arg checks
        return env.s, f"bad call: {e}"
    return env.s, None
