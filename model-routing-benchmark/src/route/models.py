"""The model clients: real Claude, and an offline fake with the same interface.

Both arms send the same system prompt, the same user prompt, the same `max_tokens` and the same
effort; only the model id differs. Prompt caching is not requested (no `cache_control`), and the
cache fields of every reply are recorded so the report can say whether any cache hit occurred.

Claude Opus 5.5 and Claude Haiku 5.5 both run adaptive thinking by default and their default effort
is `medium`; it is set explicitly so a future default change cannot move the numbers. Thinking
tokens are billed as output and count against `max_tokens`.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any

from route.code_specs import SPECS
from route.code_specs2 import SPECS2
from route.tasks import SYSTEM_PROMPT

MAX_TOKENS = 8000
EFFORT = "medium"


@dataclass
class Reply:
    text: str
    stop_reason: str
    usage: dict[str, int] = field(default_factory=dict)
    latency_s: float = 0.0
    model: str = ""  # the model id the API reports


def usage_dict(u: Any) -> dict[str, int]:
    return {
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
        "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
    }


class ClaudeModel:
    """Claude through the official Anthropic SDK (async client)."""

    live = True

    def __init__(self, client: Any = None):
        if client is None:
            import anthropic

            client = anthropic.AsyncAnthropic(max_retries=4, timeout=300.0)
        self.client = client

    async def create(self, *, model: str, prompt: str) -> Reply:
        t0 = time.perf_counter()
        r = await self.client.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": EFFORT},
        )
        latency = time.perf_counter() - t0
        text = "".join(b.text for b in r.content if b.type == "text")
        return Reply(text, r.stop_reason or "", usage_dict(r.usage), latency, r.model)


# --- the offline fake -----------------------------------------------------------------------


def ideal_response(task: dict) -> str:
    """A reply that is right: what the fake large model always says."""
    if task["kind"] == "extract":
        return json.dumps(task["key"])
    if task["kind"] == "math":
        return f"Step by step...\nANSWER: {task['key']}"
    if task["kind"] in ("extract2", "math2"):
        return json.dumps(task["key"])
    spec = next(s for s in SPECS + SPECS2 if s.key == task["spec"])
    return f"```python\n{spec.ref_src.strip()}\n```"


def _bucket(task_id: str) -> int:
    return int(hashlib.sha256(task_id.encode()).hexdigest(), 16) % 4


def flawed_response(task: dict) -> tuple[str, str]:
    """What the fake small model says on a hard task it gets wrong, and how it is wrong.

    `invalid` replies fail the validator (so a cascade escalates); `plausible` replies pass the
    validator but fail the grader (so a cascade keeps a wrong answer)."""
    if task["kind"] == "extract":
        key = dict(task["key"])
        if _bucket(task["id"]) % 2 == 0:
            return "Here is the data: " + json.dumps({k: key[k] for k in list(key)[:3]}), "invalid"
        key["line_items"] += 1  # counts the removed line: well formed, wrong
        return json.dumps(key), "plausible"
    if task["kind"] == "extract2":
        key = json.loads(json.dumps(task["key"]))
        if _bucket(task["id"]) % 2 == 0:
            key["total"] = round(key["total"] + 1, 2)  # breaks the reconciliation
            return json.dumps(key), "invalid"
        key["invoice_id"] = task["distractors"]["old_invoice"]  # consistent, wrong
        return json.dumps(key), "plausible"
    if task["kind"] == "math2":
        key = dict(task["key"])
        key[task["answer_field"]] += 5  # no longer reconciles with the intermediate values
        return json.dumps(key), "invalid"
    if task["kind"] == "math":
        if _bucket(task["id"]) % 2 == 0:
            return f"The answer is {task['key']}.", "invalid"
        return f"ANSWER: {task['key'] + 1}", "plausible"
    return "I would write a function for this.", "invalid"


class FakeModel:
    """Deterministic and free. The fake 'large' model is always right. The fake 'small' model is
    right on easy tasks and wrong on three hard tasks in four, half the time in a way the validator
    catches. Usage is billed from character counts so the cost path is exercised end to end."""

    live = False

    def __init__(self, tasks: list[dict], small: str, large: str):
        self.by_prompt = {t["prompt"]: t for t in tasks}
        self.small, self.large = small, large
        self.calls: list[str] = []

    async def create(self, *, model: str, prompt: str) -> Reply:
        self.calls.append(model)
        task = self.by_prompt[prompt]
        if model == self.small and task["difficulty"] != "easy" and _bucket(task["id"]) != 3:
            text, _ = flawed_response(task)
            out, latency = 300, 1.0
        elif model == self.small:
            text, out, latency = ideal_response(task), 300, 1.0
        else:
            text, out, latency = ideal_response(task), 900, 4.0
        usage = {
            "input_tokens": (len(SYSTEM_PROMPT) + len(prompt)) // 4,
            "output_tokens": out,
            "cache_read": 0,
            "cache_write": 0,
        }
        return Reply(text, "end_turn", usage, latency, model)
