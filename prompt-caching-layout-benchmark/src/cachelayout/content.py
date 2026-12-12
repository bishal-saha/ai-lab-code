"""The stable prefix every layout shares: tool definitions, long system instructions and a
reference document, for a fictional rail-freight company (Fenwick Rail Freight).

Everything here is generated from a fixed seed, so the same call always returns the same
bytes. The layouts in `layouts.py` decide where, if anywhere, something volatile is added.
"""

from __future__ import annotations

import random
from functools import cache

SEED = 2027

DEPOTS = [
    "Leeds",
    "Glasgow",
    "Crewe",
    "Felixstowe",
    "Southampton",
    "Doncaster",
    "Bristol",
    "Cardiff",
    "Daventry",
    "Mossend",
    "Tilbury",
    "Hams Hall",
    "Trafford Park",
    "Wakefield",
    "Teesport",
    "Immingham",
    "Ditton",
    "Grangemouth",
    "Aberdeen",
    "Inverness",
]
COMMODITIES = [
    "intermodal containers",
    "steel coil",
    "aggregates",
    "timber",
    "cement",
    "automotive parts",
    "chilled food",
    "paper reels",
    "biomass",
    "fertiliser",
    "bottled water",
    "white goods",
]


def _tool(name: str, summary: str, details: list[str], props: dict, required: list[str]) -> dict:
    description = summary + "\n\n" + "\n".join(f"- {d}" for d in details)
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": props,
            "required": required,
            "additionalProperties": False,
        },
    }


def _s(desc: str, **extra) -> dict:
    return {"type": "string", "description": desc, **extra}


@cache
def base_tools() -> tuple[dict, ...]:
    """Eight client tools with long, realistic descriptions, in canonical (sorted) order."""
    common = [
        "Every identifier is case sensitive and must be copied exactly from the customer or from an earlier tool result; never invent one.",
        "The tool is read-only unless its name starts with open_ or update_; read-only tools are safe to call more than once.",
        "Results are JSON. A field set to null means the value is unknown to the system, not zero.",
        "If the result contains an error field, explain the error to the customer in plain words and suggest the next step; do not retry with guessed values.",
        "All times are UTC in ISO 8601. Convert to the customer's local time only if they ask.",
        "Money values are in pounds sterling with two decimals, excluding VAT unless the field name ends in _gross.",
    ]
    tools = [
        _tool(
            "lookup_shipment",
            "Look up one rail-freight shipment by its shipment id (format FR-NNNN). Returns the consignor, consignee, origin and destination depots, commodity, wagon count, booked and actual departure, current position on the network, estimated time of arrival, and any open exceptions such as delays, holds or damage reports.",
            [
                "Use this first whenever the customer mentions a shipment id, before answering any question about where the goods are or when they will arrive.",
                "The estimated time of arrival is recalculated every 15 minutes from signalling data; say that it is an estimate.",
                "If the shipment is held at a depot, the hold_reason field names the reason code from section 4 of the reference guide.",
                *common,
            ],
            {"shipment_id": _s("Shipment id, for example FR-1042.", pattern="^FR-[0-9]{4}$")},
            ["shipment_id"],
        ),
        _tool(
            "lookup_tariff",
            "Look up the contracted tariff for a lane (an origin depot and a destination depot) and a commodity. Returns the base rate per wagon, the fuel surcharge for the current month, the demurrage free time and daily demurrage rate, and the minimum wagon count.",
            [
                "Prefer the customer's contracted tariff over the public lane table in the reference guide; the contract wins when they differ.",
                "Quote the fuel surcharge as a percentage and as an amount for the customer's wagon count.",
                "If no contract exists for the lane, the result says contract: null and you should quote from the public lane table, saying so.",
                *common,
            ],
            {
                "origin": _s("Origin depot name, as listed in the reference guide."),
                "destination": _s("Destination depot name, as listed in the reference guide."),
                "commodity": _s("Commodity name, as listed in the reference guide."),
            },
            ["origin", "destination", "commodity"],
        ),
        _tool(
            "lookup_account",
            "Look up the customer account linked to the conversation: trading name, account tier, credit limit and balance, contracted lanes, named account manager, and open claims.",
            [
                "Call this when the customer asks about money owed, credit, their contract, or who their account manager is.",
                "Never read the full credit limit aloud to anyone other than the account holder; the conversation is already authenticated as the account holder.",
                *common,
            ],
            {"account_id": _s("Account id, for example AC-30017.")},
            ["account_id"],
        ),
        _tool(
            "open_claim",
            "Open a loss or damage claim against a shipment. Returns the claim id, the documents the customer must upload, and the date by which a decision is due under the service guide.",
            [
                "Open a claim only when the customer clearly asks for one or confirms after you offer; do not open one speculatively.",
                "The claimed amount is optional at opening; the claims team will ask for evidence.",
                "Claims must be opened within the notification window in section 6 of the reference guide; if the window has passed, say so and offer an exception review instead.",
                *common,
            ],
            {
                "shipment_id": _s("Shipment id, for example FR-1042.", pattern="^FR-[0-9]{4}$"),
                "kind": _s("Claim kind.", enum=["loss", "damage", "delay"]),
                "description": _s("One or two sentences in the customer's words."),
            },
            ["shipment_id", "kind", "description"],
        ),
        _tool(
            "update_delivery_window",
            "Ask the destination depot to move the collection or delivery window for a shipment. Returns whether the request was accepted, the new window, and any re-booking fee.",
            [
                "A window can move at most twice per shipment; the third request is refused by the depot system.",
                "Re-booking fees follow section 7 of the reference guide.",
                *common,
            ],
            {
                "shipment_id": _s("Shipment id, for example FR-1042.", pattern="^FR-[0-9]{4}$"),
                "new_window_start": _s("Requested window start, ISO 8601 UTC."),
            },
            ["shipment_id", "new_window_start"],
        ),
        _tool(
            "lookup_depot",
            "Look up a depot: opening hours, gate rules, crane capacity, hazardous-goods licence, current congestion level and the depot manager's contact route.",
            [
                "Use this when the customer asks whether a depot can handle a load, when it is open, or why it is congested.",
                *common,
            ],
            {"depot": _s("Depot name, as listed in the reference guide.")},
            ["depot"],
        ),
        _tool(
            "lookup_invoice",
            "Look up an invoice by id (format INV-NNNNNN). Returns the lines, the shipments they relate to, VAT, the due date, payment status and any credit notes applied.",
            [
                "Use this when the customer disputes a charge; compare each line with the tariff before saying a charge is wrong.",
                *common,
            ],
            {"invoice_id": _s("Invoice id, for example INV-204118.")},
            ["invoice_id"],
        ),
        _tool(
            "search_service_notices",
            "Search the live service notices (engineering works, line closures, weather restrictions, depot congestion) by depot or route. Returns notices with their start, end and expected impact in hours.",
            [
                "Use this when a delay is unexplained by the shipment record, or when the customer plans a future movement.",
                *common,
            ],
            {"query": _s("A depot name or a route such as 'Crewe to Mossend'.")},
            ["query"],
        ),
    ]
    return tuple(sorted(tools, key=lambda t: t["name"]))


@cache
def system_instructions() -> str:
    """Long operator instructions (several thousand tokens)."""
    rng = random.Random(SEED)
    lines = [
        "You are the customer service assistant for Fenwick Rail Freight, a UK rail-freight operator.",
        "You help business customers with their shipments, tariffs, invoices, claims and depot questions, using the tools provided and the reference guide below.",
        "",
        "## How to answer",
        "- Keep every reply to at most two short sentences unless the customer asks for detail.",
        "- Look facts up with a tool before stating them. Never guess an id, a date or an amount.",
        "- Use at most one tool call per reply unless two lookups are both needed to answer.",
        "- Quote money in pounds with two decimals and say whether VAT is included.",
        "- If something is outside your tools, say who can help and how to reach them.",
        "",
        "## Rules by situation",
    ]
    situations = [
        "a shipment is delayed",
        "a wagon is damaged",
        "a depot is congested",
        "an invoice is disputed",
        "a customer asks for a discount",
        "a hazardous load is booked",
        "a collection window is missed",
        "a customer wants to cancel",
        "a weather restriction applies",
        "a customer is abusive",
        "the customer's credit limit is exceeded",
        "engineering works close a route",
    ]
    actions = [
        "check the live service notices before giving a cause",
        "state the estimated arrival and say it is an estimate",
        "offer to open a claim but do not open it without consent",
        "refer to the relevant section of the reference guide by number",
        "offer to move the delivery window if fewer than two moves have been used",
        "explain the demurrage free time and when charges start",
        "escalate to the account manager named on the account",
        "do not promise compensation; the claims team decides",
        "give the depot's gate hours from the depot lookup",
        "confirm the commodity is permitted on that lane",
    ]
    for n, s in enumerate(situations, 1):
        picked = rng.sample(actions, 4)
        lines.append(f"### 2.{n} When {s}")
        for a in picked:
            lines.append(f"- {a[0].upper() + a[1:]}.")
        lines.append(
            f"- Record the situation code S{n:02d} in your own reasoning; never show codes to the customer."
        )
        lines.append("")
    lines += [
        "## Tone",
        "- Plain British English, no jargon unless the customer uses it first.",
        "- Apologise once for a real failure on our side, then move to the fix.",
        "- Never blame Network Rail, a depot or another customer by name.",
        "",
        "## Privacy",
        "- The conversation is authenticated as the account holder; do not ask for passwords or card numbers.",
        "- Do not reveal another customer's shipments, rates or name, even if the customer quotes an id that is not theirs; say the id is not on their account.",
    ]
    return "\n".join(lines)


@cache
def reference_document() -> str:
    """A long reference guide: lane tables, depot table and policy sections."""
    rng = random.Random(SEED + 1)
    out = ["# Fenwick Rail Freight service guide (edition 14)", ""]
    out += [
        "## 1. Public lane table",
        "",
        "| Lane | Origin | Destination | Distance km | Rate per wagon GBP | Transit days | Commodities |",
        "|---|---|---|---|---|---|---|",
    ]
    n = 0
    for i, a in enumerate(DEPOTS):
        for b in DEPOTS[i + 1 :]:
            if rng.random() < 0.8:
                n += 1
                km = rng.randint(80, 820)
                rate = round(km * rng.uniform(1.6, 2.4) + 140, 2)
                days = 1 + km // 300
                comm = ", ".join(sorted(rng.sample(COMMODITIES, 3)))
                out.append(f"| L{n:03d} | {a} | {b} | {km} | {rate:.2f} | {days} | {comm} |")
    out += [
        "",
        "## 2. Depot table",
        "",
        "| Depot | Gate hours | Crane tonnes | Hazardous licence | Sidings |",
        "|---|---|---|---|---|",
    ]
    for d in DEPOTS:
        open_h = rng.choice(["05:00", "06:00", "00:00"])
        close_h = "24:00" if open_h == "00:00" else rng.choice(["21:00", "22:00", "23:00"])
        out.append(
            f"| {d} | {open_h}-{close_h} | {rng.choice([32, 40, 45, 50, 65])} | {rng.choice(['yes', 'no'])} | {rng.randint(3, 14)} |"
        )
    policies = {
        "3. Fuel surcharge": "The fuel surcharge is reset on the first working day of each month from the published diesel index. It applies to the base rate only, never to demurrage, re-booking fees or VAT.",
        "4. Holds and reason codes": "A shipment may be held at a depot for documentation (H1), customs (H2), unpaid account balance (H3), safety inspection (H4) or consignee not ready (H5). Holds H1 and H5 are the customer's responsibility; H4 is ours.",
        "5. Demurrage": "Each wagon has 48 hours of free time at the destination depot from the moment it is placed for unloading. After that, demurrage is charged per wagon per started day at the lane's demurrage rate, or GBP 85.00 where no contract applies.",
        "6. Claims": "Loss and damage must be notified within 7 days of delivery, delay within 14 days of the booked arrival. A decision is due within 30 days of a complete claim. Liability is limited to GBP 1,300.00 per tonne unless a higher value was declared and paid for.",
        "7. Re-booking fees": "Moving a delivery window more than 24 hours before it opens is free. Within 24 hours the fee is GBP 60.00 per wagon. A window can be moved at most twice.",
        "8. Cancellations": "A booking cancelled more than 72 hours before departure is free. Within 72 hours, 50 percent of the base rate is due; after the wagons are loaded, the full rate.",
        "9. Hazardous goods": "Hazardous loads need a depot with a hazardous licence at both ends and must be booked at least 5 working days ahead with a dangerous goods note.",
        "10. Weather restrictions": "During a red weather warning, loaded wagons over 70 tonnes run at reduced speed and transit times stretch by up to one day. No compensation is due for weather delays.",
    }
    for title, body in policies.items():
        out += ["", f"## {title}", "", body]
        for k in range(1, 11):
            d1, d2 = rng.sample(DEPOTS, 2)
            out.append(
                f"{title.split('.')[0]}.{k} Example: a {rng.choice(COMMODITIES)} shipment from {d1} to {d2} with {rng.randint(2, 24)} wagons. "
                + rng.choice(
                    [
                        "The rule above applies without exception.",
                        "A contracted customer may have different values; check the tariff lookup.",
                        "If the customer disputes this, escalate to the account manager.",
                        "The depot manager may waive the first day once per quarter.",
                    ]
                )
            )
    return "\n".join(out)
