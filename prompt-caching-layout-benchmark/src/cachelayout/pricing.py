"""Prices (USD per million tokens) and the cost of one call from its reported usage.

First-party Claude API list prices, checked against the docs on 2026-12-11. Every call is
costed from the usage fields the API returns, never from an assumption:

    cost = input_tokens                * input
         + cache_creation_input_tokens * cache write (5-minute TTL; this experiment uses no 1h)
         + cache_read_input_tokens     * cache read
         + output_tokens               * output

`input_tokens` is only the uncached remainder; the prompt is the sum of the three input fields.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

SOURCES = {
    "pricing": "https://platform.claude.com/docs/en/about-claude/pricing",
    "prompt_caching": "https://platform.claude.com/docs/en/build-with-claude/prompt-caching",
    "token_counting": "https://platform.claude.com/docs/en/build-with-claude/token-counting",
}
VERIFIED = "2026-12-11"


@dataclass(frozen=True)
class Price:
    input: float
    cache_write_5m: float
    cache_write_1h: float
    cache_read: float
    output: float


# Claude Haiku 5.5 is priced by prompt length: a prompt over 100,000 tokens (all input fields
# counted, cache reads included) pays the higher row for the whole request.
HAIKU_LONG_PROMPT = 100_000
PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(0.10, 0.125, 0.20, 0.01, 0.50),
    "claude-haiku-5-5@long": Price(0.50, 0.625, 1.00, 0.05, 2.50),
    "claude-sonnet-5-5": Price(2.00, 2.50, 4.00, 0.10, 10.00),  # cache read is 0.05x here
    "fake": Price(0.10, 0.125, 0.20, 0.01, 0.50),  # bills like Haiku so the dry run is realistic
}
ALIASES = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5"}

# Minimum cacheable prompt length on the Claude API for the models used here (prompt-caching docs).
MIN_CACHEABLE = {"claude-haiku-5-5": 512, "claude-sonnet-5-5": 512, "fake": 512}


def resolve(model: str) -> str:
    return ALIASES.get(model, model)


def price_for(model: str, prompt_tokens: int) -> Price:
    model = resolve(model)
    if model == "claude-haiku-5-5" and prompt_tokens > HAIKU_LONG_PROMPT:
        return PRICES["claude-haiku-5-5@long"]
    return PRICES[model]


def prompt_tokens(usage: dict) -> int:
    return (
        usage.get("input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0)
        + usage.get("cache_read_input_tokens", 0)
    )


def cost_usd(model: str, usage: dict) -> float:
    p = price_for(model, prompt_tokens(usage))
    creation = usage.get("cache_creation_input_tokens", 0)
    split = usage.get("cache_creation") or {}
    w1h = split.get("ephemeral_1h_input_tokens", 0) or 0
    w5m = creation - w1h
    total = (
        usage.get("input_tokens", 0) * p.input
        + w5m * p.cache_write_5m
        + w1h * p.cache_write_1h
        + usage.get("cache_read_input_tokens", 0) * p.cache_read
        + usage.get("output_tokens", 0) * p.output
    )
    return total / 1e6


def worst_case_usd(model: str, prompt_tokens_estimate: int, max_tokens: int) -> float:
    """The most one call can cost: every prompt token billed at the dearest input rate this
    experiment can be charged (a 5-minute cache write; no request asks for the 1h TTL) and the
    full max_tokens of output (thinking, if any, counts inside max_tokens)."""
    p = price_for(model, prompt_tokens_estimate)
    dearest_input = max(p.input, p.cache_write_5m)
    return (prompt_tokens_estimate * dearest_input + max_tokens * p.output) / 1e6


def price_table() -> dict[str, dict]:
    return {k: asdict(v) for k, v in PRICES.items() if k != "fake"}
