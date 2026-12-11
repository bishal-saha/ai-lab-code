"""The conversations: who is talking, what they ask each turn, and what the tools return.

Each conversation is one authenticated customer asking four short questions, each of which
needs one tool lookup. Tool results are deterministic (seeded by the arguments), so the
only thing that varies between layouts is the prompt layout and the model's own replies.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass

from cachelayout.content import COMMODITIES, DEPOTS


@dataclass(frozen=True)
class Customer:
    name: str
    account_id: str
    tier: str
    shipment_id: str
    invoice_id: str


def customer(conv: int) -> Customer:
    rng = random.Random(1000 + conv)
    first = rng.choice(
        ["Priya", "Tom", "Aisha", "Gareth", "Mei", "Callum", "Nadia", "Owen", "Ruth", "Iqbal"]
    )
    last = rng.choice(["Hughes", "Okafor", "MacLeod", "Patel", "Evans", "Brennan", "Liu", "Shah"])
    return Customer(
        name=f"{first} {last}",
        account_id=f"AC-{30000 + rng.randint(1, 9999)}",
        tier=rng.choice(["Standard", "Contract", "Strategic"]),
        shipment_id=f"FR-{rng.randint(1000, 9999)}",
        invoice_id=f"INV-{rng.randint(200000, 299999)}",
    )


def user_turns(c: Customer) -> list[str]:
    """Four questions, each answerable with one tool call."""
    return [
        f"Hi, where is shipment {c.shipment_id} right now and when will it arrive?",
        f"Can you check invoice {c.invoice_id}? The fuel surcharge looks high to me.",
        "Is the destination depot congested at the moment?",
        f"One wagon on {c.shipment_id} arrived with a dented door. Please open a damage claim.",
    ]


def _rng(name: str, args: dict) -> random.Random:
    key = name + json.dumps(args, sort_keys=True)
    return random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))


def run_tool(name: str, args: dict) -> str:
    """A fake backend: a plausible JSON record, the same for the same arguments."""
    r = _rng(name, args)
    o, d = r.sample(DEPOTS, 2)
    if name == "lookup_shipment":
        rec = {
            "shipment_id": args.get("shipment_id"),
            "origin": o,
            "destination": d,
            "commodity": r.choice(COMMODITIES),
            "wagons": r.randint(4, 24),
            "position": f"approaching {r.choice(DEPOTS)}",
            "eta": f"2026-12-{r.randint(12, 15)}T{r.randint(6, 21):02d}:{r.choice(['00', '15', '30', '45'])}:00Z",
            "exceptions": [
                {"type": "delay", "minutes": r.randint(20, 240), "cause": "engineering works"}
            ],
        }
    elif name == "lookup_invoice":
        base = round(r.uniform(2000, 9000), 2)
        fuel = round(base * r.uniform(0.08, 0.16), 2)
        rec = {
            "invoice_id": args.get("invoice_id"),
            "lines": [
                {"item": "base rate", "amount": base},
                {"item": "fuel surcharge", "amount": fuel, "percent": round(100 * fuel / base, 1)},
            ],
            "vat": round((base + fuel) * 0.2, 2),
            "status": "unpaid",
            "due": "2026-12-31",
        }
    elif name == "lookup_depot":
        rec = {
            "depot": args.get("depot"),
            "gate_hours": "06:00-22:00",
            "congestion": r.choice(["low", "moderate", "high"]),
            "queued_wagons": r.randint(0, 60),
        }
    elif name == "open_claim":
        rec = {
            "claim_id": f"CL-{r.randint(10000, 99999)}",
            "documents": ["photos of the damage", "signed delivery note"],
            "decision_due": "2027-01-11",
        }
    elif name == "search_service_notices":
        rec = {
            "notices": [
                {
                    "route": args.get("query"),
                    "kind": "engineering works",
                    "impact_hours": r.randint(1, 6),
                }
            ]
        }
    else:
        rec = {"result": "ok", "note": f"{name} returned no further detail"}
    return json.dumps(rec, sort_keys=True)
