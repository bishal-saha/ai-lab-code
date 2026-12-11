"""The grid cells, the prompt, and the two model clients (real Claude and an offline fake).

On Claude Sonnet 5.5 and Claude Opus 5.5 a fixed thinking budget (`budget_tokens`) is
rejected with a 400. Thinking depth is steered with `output_config.effort`
(low / medium / high / xhigh / max) under adaptive thinking, the default. Sonnet 5.5 can turn
thinking off with `thinking: {"type": "between_tools"}`, accepted only at effort high or
below; Opus 5.5 cannot turn thinking off at all. So this experiment compares effort levels,
not token budgets.

The plan comes back through structured outputs (`output_config.format`, a JSON schema with
one branch per tool), so every answer is schema-valid JSON unless it is cut off or refused.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any

import anthropic

from effort.domain import POLICY, plan_schema, tool_spec_text
from effort.tasks import Task, user_prompt

MAX_TOKENS = 8000  # pilot outputs (thinking included) stayed under 600 tokens


@dataclass(frozen=True)
class Cell:
    name: str
    model: str
    effort: str
    thinking: str  # "adaptive" | "between_tools"

    def request_kwargs(self) -> dict[str, Any]:
        kw: dict[str, Any] = {}
        if self.thinking == "between_tools":
            kw["thinking"] = {"type": "between_tools"}
        return kw


SONNET, OPUS = "claude-sonnet-5-5", "claude-opus-5-5"
CELLS = {
    c.name: c
    for c in [
        # "off" keeps the model's default effort (high): between_tools is only valid at high or below
        Cell("sonnet-off", SONNET, "high", "between_tools"),
        Cell("sonnet-low", SONNET, "low", "adaptive"),
        Cell("sonnet-medium", SONNET, "medium", "adaptive"),
        Cell("sonnet-high", SONNET, "high", "adaptive"),
        Cell("sonnet-xhigh", SONNET, "xhigh", "adaptive"),
        Cell("opus-low", OPUS, "low", "adaptive"),
        Cell("opus-high", OPUS, "high", "adaptive"),
    ]
}

SYSTEM = f"""\
You are the planning component of an outdoor-gear shop's back office. For each support \
ticket you write the complete sequence of tool calls that fulfils it. Your plan is executed \
exactly as written, top to bottom, by a system that cannot ask questions, so it must be \
correct and complete on the first try.

## Tools
{tool_spec_text()}

## Policy (enforced; a call that breaks it fails the whole plan)
{POLICY}

## Output
Return JSON: {{"declined": bool, "steps": [{{"tool": name, "args": {{...}}}}, ...]}}.
- Use exact ids from the state. Every argument listed for a tool is required.
- Ids created by an earlier step (shipment, return or refund ids) may be referenced in a later \
step's string argument as "$stepN", where N is the 1-based position of the step that created \
it. You may also write the id directly if you know its format.
- Include only the calls the ticket and the policy require.
"""


@dataclass
class Reply:
    text: str
    stop_reason: str
    usage: dict[str, int]
    latency_s: float
    model_id: str


def usage_dict(u: Any) -> dict[str, int]:
    return {
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_read": u.cache_read_input_tokens or 0,
        "cache_write": u.cache_creation_input_tokens or 0,
    }


def prompt_chars(task: Task) -> int:
    return len(SYSTEM) + len(user_prompt(task)) + len(json.dumps(plan_schema()))


class ClaudeModel:
    def __init__(self, client: anthropic.AsyncAnthropic | None = None):
        # Few retries: a retry adds to measured latency (noted in the README).
        self.client = client or anthropic.AsyncAnthropic(max_retries=3, timeout=600)

    async def plan(self, cell: Cell, task: Task) -> Reply:
        t0 = time.perf_counter()
        r = await self.client.messages.create(
            model=cell.model,
            max_tokens=MAX_TOKENS,
            # Cache only the system prompt (identical in every call). Caching the whole prompt
            # let cells that share a task read each other's cache, so cost depended on run order.
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user_prompt(task)}],
            output_config={
                "effort": cell.effort,
                "format": {"type": "json_schema", "schema": plan_schema()},
            },
            **cell.request_kwargs(),
        )
        latency = time.perf_counter() - t0
        text = "".join(b.text for b in r.content if b.type == "text")
        return Reply(text, r.stop_reason or "", usage_dict(r.usage), latency, r.model)


class FakeModel:
    """Offline stand-in. Answers with the reference plan, except for a deterministic share of
    tasks (by hash) where it drops the last step; more 'effort' means fewer mistakes and more
    output tokens. Its numbers mean nothing about real models."""

    ERROR_RATE = {"low": 0.4, "medium": 0.3, "high": 0.2, "xhigh": 0.1, "max": 0.05}

    async def plan(self, cell: Cell, task: Task) -> Reply:
        h = int(hashlib.sha256(f"{cell.name}/{task.id}".encode()).hexdigest(), 16) % 1000 / 1000
        rate = self.ERROR_RATE[cell.effort] + (0.1 if cell.thinking == "between_tools" else 0)
        steps = list(task.reference)
        if h < rate and steps:
            steps = steps[:-1]
        text = json.dumps({"declined": not task.reference, "steps": steps})
        thinking = (
            0
            if cell.thinking == "between_tools"
            else 400 * (1 + list(self.ERROR_RATE).index(cell.effort))
        )
        usage = {
            "input_tokens": len(user_prompt(task)) // 4,
            "output_tokens": len(text) // 4 + thinking,
            "cache_read": len(SYSTEM) // 4,
            "cache_write": 0,
        }
        return Reply(text, "end_turn", usage, 0.5 + thinking / 1000, "fake")
