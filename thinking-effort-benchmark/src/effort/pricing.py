"""Prices (USD per million tokens) and the per-call cost formulas.

Claude API first-party list prices, verified 2026-12-11 against
https://platform.claude.com/docs/en/about-claude/pricing :
- Claude Sonnet 5.5: $2 input / $10 output; 5-minute cache write 1.25x input; cache read 0.05x.
- Claude Opus 5.5: $4 input / $20 output; same multipliers.
Thinking tokens are billed as output tokens and are included in `usage.output_tokens`.
"""

from __future__ import annotations

PRICES = {
    # model: (input, output)
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "fake": (2.00, 10.00),  # the offline fake bills at Sonnet prices so the maths is exercised
}
CACHE_WRITE_X = 1.25
CACHE_READ_X = {"claude-sonnet-5-5": 0.05, "claude-opus-5-5": 0.05, "fake": 0.05}
SOURCES = [
    "https://platform.claude.com/docs/en/about-claude/pricing",
    "https://platform.claude.com/docs/en/build-with-claude/effort",
    "https://platform.claude.com/docs/en/build-with-claude/thinking",
    "https://platform.claude.com/docs/en/models/sonnet-5-5/migration-guide",
]
CHARS_PER_TOKEN_FLOOR = 2.5  # conservative: real prompts here run ~3.3 chars/token


def cost_usd(
    model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0
) -> float:
    inp, out = PRICES[model]
    total = (
        input_tokens * inp
        + cache_write * inp * CACHE_WRITE_X
        + cache_read * inp * CACHE_READ_X[model]
        + output_tokens * out
    ) / 1e6
    return round(total, 8)


def worst_case_usd(model: str, prompt_chars: int, max_tokens: int) -> float:
    """Upper bound for one call before it is made: every input token billed as a cache write
    (the dearest input rate), tokens over-estimated from characters, and the full max_tokens
    billed as output (thinking included)."""
    inp, out = PRICES[model]
    est_in = int(prompt_chars / CHARS_PER_TOKEN_FLOOR) + 400  # + tool/format overhead
    return (est_in * inp * CACHE_WRITE_X + max_tokens * out) / 1e6
