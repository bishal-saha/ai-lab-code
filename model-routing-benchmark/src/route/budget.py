"""The spending cap and the spend ledger.

Every live call is gated twice:

1. Before the call, its worst case (input bound at the dearest input rate + `max_tokens` at the
   output rate, thinking included) is **reserved**. If what is already spent, plus what other
   in-flight calls have reserved, plus this worst case would pass the cap, the call is refused
   with `BudgetExceeded` and never sent.
2. After the call, the reservation is released and the actual cost, from `response.usage`, is
   added to the spend and appended to `results/spend.jsonl`.

The cap for a run is the smaller of `--max-usd` and what the hard cap (USD 5.00 for this
experiment, pilots and reruns included) leaves after everything already in the ledger.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

HARD_CAP_USD = 5.00


class BudgetExceeded(Exception):
    """A call was refused because its worst case would pass the cap."""


class Budget:
    def __init__(self, cap_usd: float):
        self.cap = cap_usd
        self.spent = 0.0
        self.reserved = 0.0
        self.refused = 0
        self._lock = asyncio.Lock()

    async def reserve(self, worst_usd: float) -> None:
        async with self._lock:
            if self.spent + self.reserved + worst_usd > self.cap:
                self.refused += 1
                raise BudgetExceeded(
                    f"spent {self.spent:.4f} + reserved {self.reserved:.4f} + worst case "
                    f"{worst_usd:.4f} > cap {self.cap:.4f}"
                )
            self.reserved += worst_usd

    async def settle(self, worst_usd: float, actual_usd: float) -> None:
        async with self._lock:
            self.reserved -= worst_usd
            self.spent += actual_usd


class Ledger:
    """Append-only record of every billed call, across every run of this experiment."""

    def __init__(self, path: Path | None):
        self.path = path

    def total(self) -> float:
        if not self.path or not self.path.exists():
            return 0.0
        return sum(
            json.loads(line)["cost_usd"] for line in self.path.read_text().splitlines() if line
        )

    def append(self, entry: dict) -> None:
        if not self.path:
            return
        entry = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), **entry}
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")


def run_cap(max_usd: float, ledger: Ledger, hard_cap: float = HARD_CAP_USD) -> float:
    """What this run may spend: never more than the hard cap minus the ledger."""
    return max(0.0, min(max_usd, hard_cap - ledger.total()))
