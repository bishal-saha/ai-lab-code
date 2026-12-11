"""The spending cap. Checked before every call against that call's worst case, and kept across
runs in results/spend.jsonl (pilot included), so the cap covers the whole experiment.
"""

from __future__ import annotations

import json
from pathlib import Path

HARD_CAP_USD = 5.00  # the owner's approved ceiling for this experiment, all runs together


class BudgetExceeded(Exception):
    """The next call's worst case would cross the cap; nothing was sent."""


class Budget:
    def __init__(self, max_usd: float, ledger: Path | None = None):
        if max_usd > HARD_CAP_USD:
            raise ValueError(f"--max-usd {max_usd:.2f} is above the hard cap of {HARD_CAP_USD:.2f}")
        self.max_usd = max_usd
        self.ledger = ledger
        self.spent = 0.0
        if ledger and ledger.exists():
            for line in ledger.read_text().splitlines():
                if line.strip():
                    self.spent += json.loads(line)["cost_usd"]

    def check(self, worst_case: float) -> None:
        """Refuse a call whose worst case would take total spend past the cap."""
        if self.spent + worst_case > self.max_usd:
            raise BudgetExceeded(
                f"spent ${self.spent:.4f} + worst case ${worst_case:.4f} > cap ${self.max_usd:.2f}"
            )

    def record(self, cost: float, row: dict) -> None:
        self.spent += cost
        if self.ledger:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            with self.ledger.open("a") as f:
                f.write(json.dumps({**row, "cost_usd": cost}) + "\n")
