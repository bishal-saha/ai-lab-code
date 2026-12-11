"""Per-model prices (USD per million tokens) and the cost of one call.

First-party Claude API list prices, read from the pricing page on 2026-12-11:
https://platform.claude.com/docs/en/about-claude/pricing

Claude Haiku 5.5 is priced by prompt length; every prompt here is far below its 100,000-token
threshold, but `worst_case_usd` still uses the higher tier when a bound crosses it. Thinking tokens
are billed as output tokens and count against `max_tokens`, so `max_tokens` at the output price
bounds a call's output cost, thinking included.
"""

from __future__ import annotations

PRICE_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
PRICES_VERIFIED = "2026-12-11"

SMALL = "claude-haiku-5-5"
LARGE = "claude-opus-5-5"

# model: input, output, 5-minute cache write, cache read (hit)
PRICES: dict[str, dict[str, float]] = {
    SMALL: {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01},
    LARGE: {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.20},
    "fake-small": {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01},
    "fake-large": {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.20},
}
# Claude Haiku 5.5 above 100,000 prompt tokens (input + cache reads + cache writes)
HAIKU_LONG = {"input": 0.50, "output": 2.50, "cache_write": 0.625, "cache_read": 0.05}
HAIKU_LONG_THRESHOLD = 100_000


def _rates(model: str, prompt_tokens: int) -> dict[str, float]:
    if model in (SMALL, "fake-small") and prompt_tokens > HAIKU_LONG_THRESHOLD:
        return HAIKU_LONG
    return PRICES[model]


def cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_read: int = 0,
    cache_write: int = 0,
) -> float:
    """The cost of one call from its reported usage."""
    r = _rates(model, input_tokens + cache_read + cache_write)
    total = (
        input_tokens * r["input"]
        + output_tokens * r["output"]
        + cache_read * r["cache_read"]
        + cache_write * r["cache_write"]
    ) / 1e6
    return round(total, 8)


def worst_case_usd(model: str, input_bound: int, max_tokens: int) -> float:
    """The most one call can cost: every input token at the dearest input rate (a cache write),
    and every allowed output token (thinking included) at the output rate."""
    r = _rates(model, input_bound)
    return (input_bound * max(r["input"], r["cache_write"]) + max_tokens * r["output"]) / 1e6


def input_bound(*texts: str, overhead: int = 400) -> int:
    """An upper bound on a prompt's input tokens without a counting call.

    For ASCII text a token covers at least one character, so the character count bounds the
    token count; `overhead` covers role markers and the API's own framing."""
    return sum(len(t.encode("utf-8")) for t in texts) + overhead
