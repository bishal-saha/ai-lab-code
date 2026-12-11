"""Six prompt layouts over the same content. Each builds the request for one model call.

Render order on the API is tools -> system -> messages, and the cache is a prefix match:
one changed byte invalidates every cache entry after it. The layouts differ only in where a
volatile value sits, whether the tool order is stable, and which request parameters change.

    L1  stable first: breakpoints on the last tool and the last system block, plus top-level
        automatic caching for the growing conversation
    L2  L1 plus a timestamp and request id at the top of the system prompt, new every call
    L3  L1 plus a per-customer line inside the first tool description (fixed per conversation)
    L4  L1 but the tools are shuffled on every call (unordered dict/set serialisation)
    L5  no cache_control anywhere: caching is opt-in, so this is the no-cache baseline
    L6  L1 but tool_choice alternates auto/none between calls (the docs list tool_choice as
        invalidating the messages cache)
    L7  L1 but effort alternates medium/low between calls (the docs say an effort change
        always invalidates the messages cache; medium is Haiku 5.5's default)

Every layout carries a `salt` at the very start of the tools (fixed per phase and layout), so
one layout never reads a cache entry another layout, or an earlier run, wrote.
"""

from __future__ import annotations

import copy
import json
import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from cachelayout.content import base_tools, reference_document, system_instructions
from cachelayout.conversation import Customer

LAYOUTS: dict[str, str] = {
    "L1": "stable first, breakpoints placed correctly",
    "L2": "timestamp + request id at top of system",
    "L3": "per-customer line inside the tools",
    "L4": "tool order shuffled every call",
    "L5": "no cache_control (caching off)",
    "L6": "tool_choice alternates auto/none",
    "L7": "effort alternates medium/low",
}

EPHEMERAL = {"type": "ephemeral"}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _request_id() -> str:
    return uuid.uuid4().hex


@dataclass
class CallContext:
    salt: str  # fixed per phase and layout
    conv: int  # conversation index
    call: int  # call index within the conversation
    customer: Customer
    clock: Callable[[], str] = field(default=_now)
    new_id: Callable[[], str] = field(default=_request_id)


def _tools(layout: str, ctx: CallContext) -> list[dict]:
    tools = [copy.deepcopy(t) for t in base_tools()]
    first = tools[0]
    lead = f"[Catalogue {ctx.salt}] "
    if layout == "L3":
        c = ctx.customer
        lead += f"This conversation is authenticated as {c.name} (account {c.account_id}, {c.tier} tier). "
    first["description"] = lead + first["description"]
    if layout == "L4":
        # Simulates iterating an unordered collection: a new order on every call.
        random.Random(f"{ctx.salt}/{ctx.conv}/{ctx.call}").shuffle(tools)
    if layout != "L5":
        tools[-1]["cache_control"] = dict(EPHEMERAL)
    return tools


def _system(layout: str, ctx: CallContext) -> list[dict]:
    head = system_instructions()
    if layout == "L2":
        head = f"Request {ctx.new_id()} received at {ctx.clock()}.\n\n" + head
    blocks = [
        {"type": "text", "text": head},
        {"type": "text", "text": reference_document()},
    ]
    if layout != "L5":
        blocks[-1]["cache_control"] = dict(EPHEMERAL)
    return blocks


def build_request(layout: str, ctx: CallContext, messages: list[dict]) -> dict:
    """The keyword arguments for one Messages API call (model and max_tokens added later)."""
    if layout not in LAYOUTS:
        raise ValueError(f"unknown layout {layout}")
    req: dict = {
        "tools": _tools(layout, ctx),
        "system": _system(layout, ctx),
        "messages": copy.deepcopy(messages),
        "tool_choice": {"type": "auto"},
    }
    if layout == "L6" and ctx.call % 2 == 1:
        req["tool_choice"] = {"type": "none"}
    if layout == "L7":
        req["output_config"] = {"effort": "low" if ctx.call % 2 == 1 else "medium"}
    if layout != "L5":
        req["cache_control"] = dict(EPHEMERAL)  # automatic caching for the conversation tail
    return req


def strip_cache_control(obj):
    """A copy with every cache_control marker removed (markers are not part of the content)."""
    if isinstance(obj, dict):
        return {k: strip_cache_control(v) for k, v in obj.items() if k != "cache_control"}
    if isinstance(obj, list):
        return [strip_cache_control(v) for v in obj]
    return obj


def prefix_bytes(req: dict, part: str = "tools+system") -> bytes:
    """The rendered static prefix as bytes, markers stripped, for byte-identity checks."""
    parts = {"tools": req["tools"], "system": req["system"]}
    if part == "tools":
        parts = {"tools": req["tools"]}
    return json.dumps(strip_cache_control(parts), ensure_ascii=False).encode()


def breakpoint_count(req: dict) -> int:
    n = 1 if "cache_control" in req else 0
    n += sum(1 for t in req["tools"] if "cache_control" in t)
    n += sum(1 for b in req["system"] if "cache_control" in b)
    return n
