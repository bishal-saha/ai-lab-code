"""Two models behind one interface: Claude through the Anthropic SDK (streaming, for time to
first token), and an offline fake whose usage comes from a small prompt-cache simulator.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field

from cachelayout.pricing import MIN_CACHEABLE, resolve

# Thinking off where the model allows it: the subject is input cost, and thinking would add
# output tokens and noise. Haiku 5.5 accepts {"type": "disabled"} at effort high or below (its
# default effort is medium); Sonnet 5.5 rejects "disabled" and uses "between_tools" instead.
THINKING = {
    "claude-haiku-5-5": {"type": "disabled"},
    "claude-sonnet-5-5": {"type": "between_tools"},
}


@dataclass
class Reply:
    id: str
    content: list[dict]  # text and tool_use blocks, as dicts ready to append to history
    usage: dict
    stop_reason: str
    ttft_s: float | None  # request start to the first content delta
    total_s: float
    diagnostics: dict | None = None
    raw_usage: dict = field(default_factory=dict)


def _blocks(content) -> list[dict]:
    out = []
    for b in content:
        if b.type == "text":
            out.append({"type": "text", "text": b.text})
        elif b.type == "tool_use":
            out.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
    return out


def usage_dict(u) -> dict:
    d = {
        "input_tokens": u.input_tokens or 0,
        "output_tokens": u.output_tokens or 0,
        "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
        "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
    }
    cc = getattr(u, "cache_creation", None)
    if cc is not None:
        d["cache_creation"] = {
            "ephemeral_5m_input_tokens": getattr(cc, "ephemeral_5m_input_tokens", 0) or 0,
            "ephemeral_1h_input_tokens": getattr(cc, "ephemeral_1h_input_tokens", 0) or 0,
        }
    return d


class ClaudeModel:
    def __init__(self, model: str, max_tokens: int, client=None, diagnostics: bool = True):
        import anthropic

        self.model = resolve(model)
        self.max_tokens = max_tokens
        self.diagnostics = diagnostics
        self.client = client or anthropic.Anthropic(max_retries=4)

    def _params(self, req: dict) -> dict:
        return {"model": self.model, "thinking": THINKING[self.model], **req}

    def count_tokens(self, req: dict) -> int:
        """The prompt size before sending (the token counting endpoint is free)."""
        return self.client.messages.count_tokens(**self._params(req)).input_tokens

    def call(self, req: dict, previous_id: str | None) -> Reply:
        params = {**self._params(req), "max_tokens": self.max_tokens}
        if self.diagnostics:
            params["diagnostics"] = {"previous_message_id": previous_id}
        t0 = time.perf_counter()
        ttft = None
        with self.client.messages.stream(**params) as stream:
            for event in stream:
                if ttft is None and event.type == "content_block_delta":
                    ttft = time.perf_counter() - t0
            msg = stream.get_final_message()
        total = time.perf_counter() - t0
        diag = getattr(msg, "diagnostics", None)
        diag_d = diag.model_dump() if diag is not None and hasattr(diag, "model_dump") else diag
        return Reply(
            id=msg.id,
            content=_blocks(msg.content),
            usage=usage_dict(msg.usage),
            stop_reason=msg.stop_reason or "",
            ttft_s=ttft,
            total_s=total,
            diagnostics=diag_d,
            raw_usage=msg.usage.model_dump(),
        )


# ---------------------------------------------------------------- the offline fake

TOOL_SYSTEM_TOKENS = 286  # tool-use system prompt added when tools are present (pricing page)
LOOKBACK = 20  # positions each breakpoint walks back to find an earlier entry


def est_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def render_blocks(req: dict) -> tuple[list[str], list[int], list[int]]:
    """Flatten a request in render order (tools -> system -> request params -> messages) into
    (canonical block strings, token estimates, breakpoint indexes)."""
    keys, toks, bps = [], [], []

    def add(obj, tokens: int, marked: bool) -> None:
        keys.append(json.dumps(obj, sort_keys=True))
        toks.append(tokens)
        if marked:
            bps.append(len(keys) - 1)

    if req.get("tools"):
        add({"tool_system": True}, TOOL_SYSTEM_TOKENS, False)
    for t in req.get("tools", []):
        clean = {k: v for k, v in t.items() if k != "cache_control"}
        add({"tool": clean}, est_tokens(json.dumps(clean)), "cache_control" in t)
    for b in req.get("system", []):
        add({"system": b["text"]}, est_tokens(b["text"]), "cache_control" in b)
    # Parameters that invalidate only the messages tier render between system and messages.
    add(
        {"tool_choice": req.get("tool_choice"), "output_config": req.get("output_config")}, 1, False
    )
    for m in req["messages"]:
        content = (
            m["content"]
            if isinstance(m["content"], list)
            else [{"type": "text", "text": m["content"]}]
        )
        for b in content:
            clean = {k: v for k, v in b.items() if k != "cache_control"}
            add(
                {"role": m["role"], "block": clean},
                est_tokens(json.dumps(clean)),
                "cache_control" in b,
            )
    if "cache_control" in req and keys:
        last = len(keys) - 1
        if last not in bps:
            bps.append(last)
    return keys, toks, sorted(bps)


class CacheSimulator:
    """Prefix-hash cache: entries are written only at breakpoints; a breakpoint reads the
    longest entry found within the lookback window; writes bill the delta past the read."""

    def __init__(self, min_tokens: int = 512):
        self.min_tokens = min_tokens
        self.entries: set[str] = set()

    def usage(self, req: dict, output_tokens: int) -> dict:
        keys, toks, bps = render_blocks(req)
        hashes, cum, h, c = [], [], hashlib.sha256(), 0
        for k, t in zip(keys, toks, strict=True):
            h.update(k.encode())
            hashes.append(h.copy().hexdigest())
            c += t
            cum.append(c)
        total = cum[-1] if cum else 0
        read = 0
        for b in bps:
            for q in range(b, max(-1, b - LOOKBACK), -1):
                if hashes[q] in self.entries:
                    read = max(read, cum[q])
                    break
        write = 0
        if bps and cum[bps[-1]] >= self.min_tokens:
            write = max(0, cum[bps[-1]] - read)
        for b in bps:
            if cum[b] >= self.min_tokens:
                self.entries.add(hashes[b])
        return {
            "input_tokens": total - read - write,
            "output_tokens": output_tokens,
            "cache_creation_input_tokens": write,
            "cache_read_input_tokens": read,
        }


TOOL_FOR = [
    ("where is shipment", "lookup_shipment", "shipment_id"),
    ("invoice", "lookup_invoice", "invoice_id"),
    ("congested", "lookup_depot", None),
    ("damage claim", "open_claim", "shipment_id"),
]


class FakeModel:
    """Answers like a well-behaved agent (one tool call per question, then a short reply) and
    reports usage from the cache simulator. Costs nothing."""

    model = "fake"

    def __init__(self, max_tokens: int = 300):
        self.max_tokens = max_tokens
        self.sim = CacheSimulator(MIN_CACHEABLE["fake"])
        self.n = 0

    def count_tokens(self, req: dict) -> int:
        return sum(render_blocks(req)[1])

    def call(self, req: dict, previous_id: str | None) -> Reply:
        self.n += 1
        last = req["messages"][-1]
        blocks = last["content"]
        content: list[dict]
        is_result = any(b.get("type") == "tool_result" for b in blocks)
        text = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text").lower()
        tool = next((t for t in TOOL_FOR if t[0] in text), None)
        if not is_result and tool and req.get("tool_choice", {}).get("type") != "none":
            _, name, field_name = tool
            ids = [w.strip("?.,") for w in text.upper().split() if w.startswith(("FR-", "INV-"))]
            arg = {field_name: ids[0]} if field_name and ids else {"depot": "Crewe"}
            if name == "open_claim":
                arg = {**arg, "kind": "damage", "description": "Dented wagon door."}
            content = [
                {"type": "tool_use", "id": f"toolu_fake_{self.n}", "name": name, "input": arg}
            ]
            stop = "tool_use"
        else:
            content = [{"type": "text", "text": "Done: here is the short answer you asked for."}]
            stop = "end_turn"
        usage = self.sim.usage(req, output_tokens=40)
        uncached = usage["input_tokens"] + usage["cache_creation_input_tokens"]
        return Reply(
            id=f"msg_fake_{self.n}",
            content=content,
            usage=usage,
            stop_reason=stop,
            ttft_s=0.2 + uncached * 2e-5,
            total_s=0.5 + uncached * 2e-5,
        )
