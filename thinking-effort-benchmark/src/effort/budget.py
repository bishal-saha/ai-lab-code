"""The hard spending cap, persisted across runs in results/spend.jsonl.

Every billed call appends one line (its actual cost from `usage`). A new run starts from the
sum of that file, so pilots and resumed runs all count against the same cap. Before each call
the worst case is *reserved*; a call whose worst case would take spent + reserved past the cap
is refused with `BudgetExceeded`. Concurrent calls therefore can never overshoot.
"""

from __future__ import annotations

import json
import time
from pathlib import Path


class BudgetExceeded(Exception):
    """The next call's worst case would cross the cap; it is not made."""


class Budget:
    def __init__(self, max_usd: float, ledger: Path | None = None):
        self.max_usd = max_usd
        self.ledger = ledger
        self.spent = prior_spend(ledger) if ledger else 0.0
        self.reserved = 0.0

    @property
    def remaining(self) -> float:
        return self.max_usd - self.spent - self.reserved

    def reserve(self, worst_case: float) -> None:
        if self.spent + self.reserved + worst_case > self.max_usd:
            raise BudgetExceeded(
                f"spent {self.spent:.4f} + reserved {self.reserved:.4f} + worst case "
                f"{worst_case:.4f} > cap {self.max_usd:.2f}"
            )
        self.reserved += worst_case

    def settle(self, worst_case: float, actual: float, record: dict | None = None) -> None:
        self.reserved -= worst_case
        self.spent += actual
        if self.ledger is not None:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "cost_usd": actual, **(record or {})}
            with self.ledger.open("a") as f:
                f.write(json.dumps(line) + "\n")


def prior_spend(ledger: Path) -> float:
    if not ledger.exists():
        return 0.0
    return sum(json.loads(ln)["cost_usd"] for ln in ledger.read_text().splitlines() if ln.strip())
