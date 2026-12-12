"""The three arms, one task at a time.

- `large`: the large model answers; graded.
- `small`: the small model answers; graded.
- `cascade`: the small model answers; the validator checks the reply without the answer key; if it
  fails, the same prompt goes to the large model and its reply is final (no second validation).

Every reply in every arm is also run through the validator, so the report can say how often the
validator would have caught a wrong small-model answer (and how often it flags a right one).
"""

from __future__ import annotations

from typing import Any

from route.budget import Budget, Ledger
from route.grading import grade, validate
from route.models import MAX_TOKENS
from route.pricing import cost_usd, input_bound, worst_case_usd
from route.tasks import SYSTEM_PROMPT

ARMS = ["large", "small", "cascade"]


async def call(
    client, model: str, task: dict, budget: Budget, ledger: Ledger, meta: dict
) -> dict[str, Any]:
    worst = worst_case_usd(model, input_bound(SYSTEM_PROMPT, task["prompt"]), MAX_TOKENS)
    await budget.reserve(worst)  # raises BudgetExceeded: the call is never sent
    try:
        reply = await client.create(model=model, prompt=task["prompt"])
    except BaseException:
        await budget.settle(worst, 0.0)
        raise
    u = reply.usage
    cost = cost_usd(model, u["input_tokens"], u["output_tokens"], u["cache_read"], u["cache_write"])
    await budget.settle(worst, cost)
    if client.live:
        ledger.append({**meta, "task": task["id"], "model": model, "cost_usd": cost, "usage": u})
    ok_v, why_v = (
        validate(task, reply.text) if reply.stop_reason != "max_tokens" else (False, "max_tokens")
    )
    ok_g, why_g = grade(task, reply.text)
    return {
        "model": model,
        "model_reported": reply.model,
        "stop_reason": reply.stop_reason,
        **u,
        "cost_usd": cost,
        "worst_case_usd": round(worst, 6),
        "latency_s": round(reply.latency_s, 3),
        "valid": ok_v,
        "validator": why_v,
        "correct": ok_g,
        "grader": why_g,
        "text": reply.text[:4000],
    }


async def run_job(
    client,
    arm: str,
    task: dict,
    repeat: int,
    budget: Budget,
    ledger: Ledger,
    small: str,
    large: str,
    run_id: str,
) -> dict[str, Any]:
    meta = {"run_id": run_id, "arm": arm, "repeat": repeat}
    calls: list[dict] = []
    if arm == "large":
        calls.append(await call(client, large, task, budget, ledger, meta))
    elif arm == "small":
        calls.append(await call(client, small, task, budget, ledger, meta))
    elif arm == "cascade":
        first = await call(client, small, task, budget, ledger, meta)
        calls.append(first)
        if not first["valid"]:
            calls.append(await call(client, large, task, budget, ledger, meta))
    else:
        raise ValueError(arm)
    final = calls[-1]
    return {
        "arm": arm,
        "task": task["id"],
        "kind": task["kind"],
        "difficulty": task["difficulty"],
        "repeat": repeat,
        "run_id": run_id,
        "success": final["correct"],
        "escalated": arm == "cascade" and len(calls) == 2,
        "cost_usd": round(sum(c["cost_usd"] for c in calls), 8),
        "latency_s": round(sum(c["latency_s"] for c in calls), 3),
        "calls": calls,
    }
