"""Programmatic grading: execute the model's plan and compare the end state with the reference.

A plan passes when it (1) parses, (2) runs every step without breaking a rule, and (3) leaves
the back office in exactly the state the reference plan leaves it in: same stock levels, order
statuses, shipments (with carrier), returns, refunds (with amounts) and emails. Read-only steps
are allowed and ignored. No LLM judge is involved.
"""

from __future__ import annotations

import json
from typing import Any

from effort.domain import execute, normalise
from effort.tasks import Task


def parse_plan(text: str) -> dict[str, Any] | None:
    try:
        plan = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        return None
    return plan


def _diff_keys(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def grade(task: Task, plan: dict[str, Any] | None) -> dict[str, Any]:
    if plan is None:
        return {"success": False, "reason": "unparseable", "error": None, "n_steps": 0}
    steps = plan["steps"]
    final, err = execute(task.state, task.requester, steps)
    if err:
        return {"success": False, "reason": "rule_error", "error": err, "n_steps": len(steps)}
    got, want = normalise(final), normalise(task.reference_final)
    if got != want:
        return {
            "success": False,
            "reason": "wrong_end_state",
            "error": "differs in: " + ", ".join(_diff_keys(got, want)),
            "n_steps": len(steps),
        }
    return {"success": True, "reason": "ok", "error": None, "n_steps": len(steps)}
