"""Per-model prices (USD per million tokens) used to cost each episode.

First-party Claude API list prices, checked on 2026-12-11 against
https://platform.claude.com/docs/en/about-claude/pricing. Cache writes are billed at 1.25x input
(5-minute TTL) on both models. Cache reads are 0.05x input on Claude Sonnet 5.5 ($0.10/MTok) and
0.1x on Claude Haiku 5.5 ($0.01/MTok).

Correction, 11 Dec 2026: this file first billed every cache read at 0.1x, which overcharged
Sonnet 5.5's reads by 2x. The committed results were repriced from their logged usage
(`python -m bill.reprice`); no model was called again.

Claude Haiku 5.5's prices above hold for prompts up to 100,000 tokens. Longer prompts are billed at
$0.50 / $2.50 and aren't modelled here, so `cost_usd` refuses them rather than underprice them.
Check the current price list before quoting costs.
"""

from __future__ import annotations

PRICES = {
    # model: (input, output)
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "fake": (0.0, 0.0),
}
CACHE_WRITE_MULT = 1.25  # 5-minute TTL, both models
CACHE_READ_MULT = {
    "claude-haiku-5-5": 0.10,
    "claude-sonnet-5-5": 0.05,
    "fake": 0.10,
}
HAIKU_LONG_PROMPT = 100_000  # above this, Haiku 5.5 bills at higher prices (not modelled)
ALIASES = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5"}


def resolve(model: str) -> str:
    return ALIASES.get(model, model)


def cost_usd(
    model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0
) -> float:
    model = resolve(model)
    prompt = input_tokens + cache_read + cache_write
    if model == "claude-haiku-5-5" and prompt > HAIKU_LONG_PROMPT:
        raise ValueError(f"Haiku prompt of {prompt} tokens: long-context prices aren't modelled")
    inp, out = PRICES[model]
    total = (
        input_tokens * inp
        + output_tokens * out
        + cache_read * inp * CACHE_READ_MULT[model]
        + cache_write * inp * CACHE_WRITE_MULT
    ) / 1e6
    return round(total, 6)
