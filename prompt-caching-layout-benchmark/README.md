# Cache Hit or Miss: Prompt Layout and Prompt-Caching Cost, Measured

> Code and raw results for **Cache Hit or Miss** in the AI Lab on iambishal.com.
> Read the page first; this folder is its runnable companion.

| | |
|---|---|
| Type | AI Lab experiment |
| Tested with | Python 3.12 · anthropic 2.20.0 · Claude Haiku 5.5 (`claude-haiku-5-5`), cross-check on Claude Sonnet 5.5 (`claude-sonnet-5-5`) · last verified 2026-12-11 |
| Run | `uv run cache-layout --dry-run` (offline, $0) · `uv run --env-file .env cache-layout` (live) |
| Tests | `uv run pytest` (offline, no key) |
| Keys | only for a live run: `ANTHROPIC_API_KEY`, see `.env.example` |

## The question

Prompt caching is a prefix match: render order is tools → system → messages, and one changed byte invalidates every cache entry after it. The docs say so plainly. How much does that actually move the hit rate and the bill in a multi-turn, tool-using conversation when the prompt is laid out well, or badly in the common ways?

Every layout sends the same content: 8 tool definitions, long operator instructions and a reference guide for a fictional rail-freight company, about **18,400 tokens** of stable prefix (counted with the token counting endpoint). Each conversation is one signed-in customer asking four short questions, each answered with one tool call and a two-sentence reply, so about 7–8 calls per conversation. Replies are capped at 300 tokens and thinking is off: the subject is input cost.

| Layout | What changes from L1 |
|---|---|
| L1 | Stable first. Breakpoints on the last tool and the last system block, plus top-level automatic caching for the growing conversation |
| L2 | A timestamp and request id at the **top of the system prompt**, new on every call |
| L3 | A per-customer line ("authenticated as …") **inside the first tool description**; fixed within a conversation, different per customer |
| L4 | The same tools in a **different order on every call** (what iterating an unordered dict or set does) |
| L5 | **No `cache_control` at all.** Caching on the Messages API is opt-in, so this is the no-cache baseline |
| L6 | `tool_choice` alternates `auto` / `none` between calls; the docs list a `tool_choice` change as invalidating the messages cache |
| L7 | `output_config.effort` alternates `medium` / `low` between calls; the docs say an effort change invalidates the messages cache (and, on some models, tools and system) |

Each layout's tools start with a salt fixed per run phase and layout, so no layout can read a cache entry another layout or an earlier run wrote. Within a layout, conversations run one after another, well inside the 5-minute TTL, so conversation 2 can read what conversation 1 wrote.

**Ground truth is the API's usage fields** on every call: `input_tokens` (the uncached remainder), `cache_creation_input_tokens`, `cache_read_input_tokens` and `output_tokens`. Each call also opts into [cache diagnostics](https://platform.claude.com/docs/en/build-with-claude/cache-diagnostics), which names where a request diverged from the previous one in the same conversation.

**Model.** The main grid runs on Claude Haiku 5.5: its minimum cacheable prompt is 512 tokens, far below the prefix, and at $0.10 / MTok input it buys ten conversations per layout for well under a dollar. Caching mechanics (prefix match, breakpoints, invalidation tiers) are the same across current models; the price multipliers are not, so a smaller Sonnet 5.5 grid re-measures the cost ratios where a cache read is 0.05x input rather than 0.1x.

## Prices used (checked 2026-12-11)

| Model | Input | 5m cache write | Cache read | Output |
|---|---|---|---|---|
| Claude Haiku 5.5 (prompts ≤ 100k tokens) | $0.10 | $0.125 (1.25x) | $0.01 (0.1x) | $0.50 |
| Claude Sonnet 5.5 | $2.00 | $2.50 (1.25x) | $0.10 (0.05x) | $10.00 |

USD per million tokens. Sources: [pricing](https://platform.claude.com/docs/en/about-claude/pricing), [prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) (minimum cacheable length 512 tokens for both models; 5-minute default TTL, refreshed on each read; caches isolated per workspace). Both are recorded in `results/results.json`.

## Run it

```bash
uv sync
uv run pytest                                   # offline: layouts, cost math, the cap, resume, report
uv run cache-layout --dry-run                   # a fake model billed by a prefix-cache simulator; $0

cp .env.example .env                            # add ANTHROPIC_API_KEY
uv run --env-file .env cache-layout --pilot --max-usd 0.5
uv run --env-file .env cache-layout --conversations 10 --max-usd 5           # Haiku 5.5 main grid
uv run --env-file .env cache-layout --model sonnet --conversations 2 --max-usd 5
uv run python -m cachelayout.report             # results/results.json and RESULTS.md
```

**The cap.** Before every call the runner counts the request's tokens (the [token counting endpoint](https://platform.claude.com/docs/en/build-with-claude/token-counting) is free), prices the worst case (every prompt token at the cache-write rate plus the full `max_tokens` of output) and refuses the call if spend so far plus that worst case would pass `--max-usd`. Spend so far is read from `results/spend.jsonl`, which keeps every billed call of every run, pilot included. `--max-usd` can't be set above the experiment's hard cap of $5.00.

**Resume.** A finished conversation goes to `results/conversations.jsonl`; rerunning the same command skips it. A conversation stopped part-way (by the cap or an error) is not kept, though its spend is. Note that a resumed grid starts with a cold cache if more than 5 minutes have passed.

**Rerun cost.** The published run cost $3.6173 in total: pilot $0.06, Haiku grid $0.53, Sonnet grid $3.03 (Results below). To rerun from scratch, move `results/` aside first, because the cap counts what `results/spend.jsonl` already holds.

**Live check.** `tests/test_live.py` (marked `live`, skipped by default) runs one L1 conversation on Haiku 5.5 and asserts that the second call reads the cache. It costs about $0.004, recorded in `spend.jsonl`. It was not run for the published results.

## What's here

| File | What it does |
|---|---|
| [`src/cachelayout/content.py`](src/cachelayout/content.py) | The stable prefix: tools, instructions, reference guide (seeded, byte-stable) |
| [`src/cachelayout/layouts.py`](src/cachelayout/layouts.py) | The seven layouts; `build_request()` is the whole difference between them |
| [`src/cachelayout/conversation.py`](src/cachelayout/conversation.py) | Customers, their four questions, a deterministic fake tool backend |
| [`src/cachelayout/models.py`](src/cachelayout/models.py) | Claude via the SDK (streaming, TTFT, diagnostics), and a fake with a prefix-cache simulator |
| [`src/cachelayout/pricing.py`](src/cachelayout/pricing.py) · [`budget.py`](src/cachelayout/budget.py) | Prices and sources, cost from usage, worst case, the cap |
| [`src/cachelayout/run.py`](src/cachelayout/run.py) · [`report.py`](src/cachelayout/report.py) | The grid runner, and results.json → RESULTS.md |
| `results/` | `spend.jsonl` (every billed call), `conversations.jsonl` (finished conversations), `run.json` (phase salts), `results.json` (everything, generated) |

## Results

**Layout moved the bill by up to 8.7x; the two parameters the docs list as invalidators barely moved it.** All figures below are from [`results/results.json`](results/results.json), rendered in [RESULTS.md](RESULTS.md). Total spend for every run, pilot included: **$3.6173** of the $5.00 cap (664 billed calls).

Claude Haiku 5.5, 10 conversations per layout (68–70 calls each):

| Layout | Hit rate | Cost per conversation | vs L1 |
|---|---|---|---|
| L1 stable first | 97.8% | $0.00191 | 1.0x |
| L2 timestamp at top of system | 21.6% | $0.01362 | 7.1x |
| L3 per-customer line in tools | 85.4% | $0.00386 | 2.0x |
| L4 tools reordered every call | 1.4% | $0.01668 | 8.7x |
| L5 no cache_control | 0.0% | $0.01314 | 6.9x |
| L6 tool_choice auto/none | 97.9% | $0.00193 | 1.008x |
| L7 effort medium/low | 97.3% | $0.00201 | 1.05x |

Claude Sonnet 5.5, 2 conversations per layout, gave the same order: L2 6.9x, L3 1.4x, L4 8.5x, L5 6.1x, L6 0.91x and L7 0.96x of L1. L6 and L7 came in under L1 because those conversations happened to make fewer calls (16 and 17, against 19).

What the numbers say:

1. **A volatile value is only as bad as its position.** L2's timestamp sits after the tools, so the breakpoint on the last tool still hit on every call. Each call read 4,154 tokens of tools and rewrote the rest of the 18.4k-token prefix. The hit rate was 21.6%, not zero, and cache diagnostics reported `system_changed` on 60 of 60 comparable calls.
2. **Reordering tools is worse than not caching.** L4 missed on every call but one, and every miss paid the 1.25x write price, so it cost more than L5 (8.7x against 6.9x). The single hit came from chance: conversation 9's first call drew the same tool order as conversation 2's fourth call 72 seconds earlier, one of 8! = 40,320 orders. Diagnostics: `tools_changed` on 60 of 60.
3. **A per-user prefix costs the cross-user share, nothing more.** L3 read 99.2% within each conversation but 0% on the first call of every new customer. L1 read 99.3% there, from the previous customer's write. With ten customers that doubled the cost (2.0x).
4. **Caching is opt-in.** L5 never read or wrote the cache on either model.
5. **`tool_choice` auto ↔ none did not invalidate anything here.** The docs list a `tool_choice` change as invalidating the messages cache. On both models L6 matched L1's hit rate, and diagnostics reported no divergence (`null` on every call). The pricing page gives the same tool-use system prompt size for `auto` and `none` (286 tokens), so the two may render identically. That is a guess: this experiment can't tell.
6. **An effort change did cost the messages tier, and only that.** On L7, diagnostics reported `unavailable` on 50 of 70 calls; the docs give that type when another prompt-affecting parameter changed. The per-call rows show what happened. The first call at the other effort still read the tools and system entry, so those tiers survived an effort change on Haiku 5.5. After that, each call read the conversation entry written two calls earlier at the same effort and rewrote the turn in between. With a conversation tail of a few hundred tokens beside an 18.4k prefix, that cost 5%.
7. **Latency didn't separate.** On Haiku, median TTFT was 0.72 s for calls that read at least 80% of their prompt from cache and 0.73 s for calls that read nothing. On Sonnet it was 1.90 s against 1.65 s. At an 18k-token prompt, measured client-side, caching showed no time-to-first-token benefit in this run.
8. **The accounting held.** The token count taken before each call matched the billed prompt (input + cache write + cache read) on all 664 calls, and no call cost more than its pre-call worst case. 3 calls stopped at the 300-token `max_tokens`.

**Rerun cost (measured):** pilot $0.0601, Haiku grid $0.5314, Sonnet grid $3.0258.

## Limitations

- **One model for the main grid, a small cross-check on a second.** Haiku 5.5 and Sonnet 5.5 only; other models have other minimums, multipliers, and (for effort and thinking) model-specific invalidation.
- **One day, one account, one workspace.** Caches are isolated per workspace and entries live at least 5 minutes; nothing here says how another account's traffic or cache eviction behaves at scale.
- **Sequential calls only.** A cache entry becomes readable only once the first response starts streaming, so parallel fan-out would read less than this.
- **Short conversations.** The conversation tail is small next to the 18k-token prefix, so a messages-tier miss (L6, L7) costs little here; it costs more in long conversations.
- **Latency is client-side** over one network path, on a small model; treat it as indicative.
- **Model replies vary** a little between layouts (reply length, the odd extra tool call), so per-conversation token totals differ by a few hundred tokens even where the layout is the same.

## Licence

MIT, see the repository's [LICENSE](../LICENSE). Fenwick Rail Freight is fictional; its data is synthetic.
