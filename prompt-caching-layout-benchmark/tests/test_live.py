"""Live check (skipped by default; run with scripts/live_check.py). About USD 0.005 on Haiku 5.5.

The standing check the prompt-caching docs recommend: a second request with the same stable
prefix must report cache_read_input_tokens > 0. Its spend goes into results/spend.jsonl under
the same cap as the experiment.
"""

from __future__ import annotations

import os
import secrets

import pytest

from cachelayout.budget import HARD_CAP_USD, Budget
from cachelayout.models import ClaudeModel
from cachelayout.run import RESULTS, run_conversation


@pytest.mark.live
def test_l1_reads_its_own_prefix_on_the_second_call():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("no ANTHROPIC_API_KEY")
    model = ClaudeModel("claude-haiku-5-5", 300)
    budget = Budget(HARD_CAP_USD, RESULTS / "spend.jsonl")
    tag = {"phase": "live-check", "model": model.model, "sdk": "live"}
    row = run_conversation(model, "L1", 0, f"live-{secrets.token_hex(3)}:L1", budget, tag)
    assert row["calls"][0]["usage"]["cache_creation_input_tokens"] > 0
    assert row["calls"][1]["usage"]["cache_read_input_tokens"] > 0
