# Think Harder? Thinking Effort vs Accuracy on Tool-Planning Tasks

> Code and raw results for **[Think Harder?](https://iambishal.com/ai-lab/projects/thinking-effort-benchmark)** in the AI Lab on iambishal.com.
> Read the page first; this folder is its runnable companion.

| | |
|---|---|
| Type | AI Lab experiment |
| Tested with | Python 3.12+ (run on 3.13) · anthropic 2.20.0 · claude-sonnet-5-5, claude-opus-5-5 · last verified 2026-12-11 |
| Run | `uv run think-harder --dry-run` (offline) · `uv run think-harder` (live) |
| Tests | `uv run pytest` (no key needed) |
| Keys | only for a live run: `ANTHROPIC_API_KEY`, see `.env.example` |

## The question

Does more thinking effort make a model better at planning a sequence of tool calls, and what does the extra thinking cost in tokens, money and latency?

**This is not a thinking-budget experiment.** On Claude Sonnet 5.5 and Claude Opus 5.5 a fixed thinking budget (`thinking: {type: "enabled", budget_tokens: N}`) is rejected with a 400. Thinking depth is steered with `output_config.effort` (`low`, `medium`, `high`, `xhigh`, `max`) under adaptive thinking: the model decides how much to think, and effort is a hint, not a ceiling. Sonnet 5.5 can also turn thinking off with `thinking: {type: "between_tools"}`, which is accepted only at effort `high` or below. Opus 5.5 cannot turn thinking off at all. So the grid compares effort levels, plus thinking off where the model allows it.

## The setup

- **Domain** ([`domain.py`](src/effort/domain.py)): a simulated back office for an outdoor-gear shop.
  - 11 tools with typed parameters: `find_customer`, `get_order`, `check_stock` (read-only), `transfer_stock`, `reserve_stock`, `create_shipment`, `update_address`, `cancel_order`, `create_return`, `issue_refund`, `send_email`.
  - A 9-rule policy: act only for the ticket's customer; transfer exactly the shortfall from the warehouse holding the most units; a carrier rule (non-US → dhl, else express → fedex, else ups); refund a cancelled order only if it was paid; one email per customer-facing action; decline forbidden tickets with an empty plan.
- **Tasks** ([`tasks.py`](src/effort/tasks.py)): 72, generated from seed 2027, each with its own small world (3 customers, 3 warehouses, 5 SKUs, 4-7 orders, most of them distractors).
  - 24 easy (1-2 steps): reserve stock, change address, ship a reserved order, cancel an unpaid order.
  - 24 hard (4-6 steps with dependencies and constraints): ship with a stock shortfall, cancel and refund a paid order, a partial return, move country then ship, two requests in one ticket; plus 4 traps (cancel a shipped order, act on another customer's order, ship an unpaid order) whose correct plan is empty.
  - 24 expert (6-7 steps), **added after the first 48 hit a ceiling** (see below): move abroad then ship with two shortfalls where the runner-up warehouse holds one unit fewer than the right source; cancel-and-refund plus ship in one ticket; return-and-refund plus ship; and an order the whole network can't fill (correct plan: empty). They are generated after the original 48, which stay byte-identical (a test checks this).
- **The model's job:** read the state and ticket and return one complete plan as JSON through structured outputs (`output_config.format`, one schema branch per tool). Ids created by earlier steps are referenced as `"$stepN"` (`"$N"` is accepted too).
- **Grading** ([`grading.py`](src/effort/grading.py)), no LLM judge: the plan is executed in the simulator. It passes only if every step obeys the rules and the final state (stock, orders, shipments with carrier, returns, refunds with amounts, emails) equals the reference plan's final state. Any valid order of steps passes; read-only calls are allowed.
- **Grid** ([`models.py`](src/effort/models.py)), every cell on the same 72 tasks, one run each; the expert tier was run a second time on the five Sonnet cells:

  | Cell | Model | Thinking | Effort |
  |---|---|---|---|
  | `sonnet-off` | claude-sonnet-5-5 | `between_tools` (off) | high |
  | `sonnet-low` / `-medium` / `-high` / `-xhigh` | claude-sonnet-5-5 | adaptive | low / medium / high / xhigh |
  | `opus-low` / `opus-high` | claude-opus-5-5 | adaptive (cannot be turned off) | low / high |

  `max_tokens` is 8,000 in every cell. The system prompt (tools, policy, output rules; about 5,000 tokens) is cached; the state and ticket (about 1,000-1,200 tokens) are not.
- **Measured per cell:** plan success rate with a 95% bootstrap CI (2,000 resamples, seed 7), split easy/hard; mean output tokens (thinking included, as billed); cost per task and per successful task from the usage the API reports; p50/p95 latency of the whole request.
- **Prices** (verified 2026-12-11, [pricing](https://platform.claude.com/docs/en/about-claude/pricing)): Sonnet 5.5 $2 / $10 per million input / output tokens, Opus 5.5 $4 / $20; cache writes 1.25x input, cache reads 0.05x input on both. Thinking tokens bill as output.

## The spending cap

The owner approved USD 5.00 for this experiment, pilots included. [`budget.py`](src/effort/budget.py) enforces it:

- every billed call appends its actual cost to `results/spend.jsonl`, and every run starts from that file's total;
- before each call the worst case is reserved: the prompt over-estimated from its characters at the cache-write rate, plus all of `max_tokens` at the output rate. A call that would take spent + reserved + worst case past `--max-usd` is refused (`BudgetExceeded`), so concurrent calls can't overshoot;
- `--max-usd` can't be set above 5.00.

## Run it

```bash
uv sync
uv run pytest                                          # offline: generator, grader, simulator, budget, cost, resume
uv run think-harder --dry-run                          # a fake model, $0, writes nothing

cp .env.example .env                                   # add ANTHROPIC_API_KEY
uv run --env-file .env think-harder --pilot --max-usd 0.5
uv run think-harder --estimate --tasks 48              # project the grid from the pilot
uv run --env-file .env think-harder --tasks 48 --max-usd 5   # resumes from results/runs.jsonl
uv run python -m effort.report                         # results/results.json + RESULTS.md
```

The expert tier's second run: `think-harder --tasks 72 --difficulty expert --repeat 2 --cells sonnet-off,sonnet-low,sonnet-medium,sonnet-high,sonnet-xhigh`.

The committed results mean a live run has nothing left to do. To rerun, move `results/` aside first. **A full rerun costs about USD 4.00** at the prices above: the 72 x 7 grid cost $3.21 here, the expert repeat $0.76, the pilot about $0.11. `--max-usd` counts cumulative spend in the new `results/spend.jsonl`.

## Learning the code

1. [`domain.py`](src/effort/domain.py): the policy text and `Env`, one method per tool. Each rule the policy states is a check here.
2. [`tasks.py`](src/effort/tasks.py): `build()` sets up one world per template and writes the reference plan beside it.
3. [`grading.py`](src/effort/grading.py): execute, then compare end states.
4. [`models.py`](src/effort/models.py) → [`run.py`](src/effort/run.py) → [`report.py`](src/effort/report.py): the request, the capped grid, the tables.

Then change something: add a rule to `POLICY` and a check to `Env`, add a template to `build()`, or add a `max` cell to `CELLS` and rerun only that cell with `--cells`.

## Results

Run on 2026-12-11. Every number below is in [RESULTS.md](RESULTS.md), generated from [`results/results.json`](results/results.json). **Total spend: $4.29 of the $5.00 cap** (650 billed calls, pilots included).

| Cell | Success, 72 tasks (95% CI) | Expert tier (n=24) | Mean output tokens | Cost / task | p50 / p95 latency |
|---|---|---|---|---|---|
| sonnet-off | 94% (89–99%) | 83% | 146 | $0.0042 | 1.9 / 2.7 s |
| sonnet-low | 99% (96–100%) | 96% | 157 | $0.0044 | 1.9 / 3.1 s |
| sonnet-medium | 97% (93–100%) | 100% | 182 | $0.0046 | 2.1 / 3.6 s |
| sonnet-high | 100% | 100% | 271 | $0.0055 | 2.5 / 4.3 s |
| sonnet-xhigh | 100% | 100% | 352 | $0.0063 | 2.9 / 5.0 s |
| opus-low | 100% | 100% | 166 | $0.0089 | 1.9 / 3.6 s |
| opus-high | 100% | 100% | 254 | $0.0107 | 2.1 / 4.7 s |

- **On easy and hard tasks, effort made no measurable difference.** Every cell scored 100% on the 24 easy tasks. On the 24 hard tasks every cell scored 100% except Sonnet at `medium` (22/24), so effort and accuracy were not monotonic there.
- **The gap shows only on the expert tier, and only with thinking off or at `low`.** Thinking off passed 20/24 and then 18/24 on a second run (pooled 79%, CI 65–92%); `low` passed 23/24 both times. `medium` and above passed 24/24 both times, as did Opus at both levels. 10 of the 12 Sonnet failures on the expert tier were one template: moving abroad, then two shortfall transfers. The failures were a reserve attempted while still short, `$stepN` references pointing at the wrong step (or garbled, such as `$stepNaN`), and one wrong carrier.
- **Thinking was short.** The model decides how much to think, and here it thought little. Mean output, thinking included, went from 146 tokens (off) to 352 (`xhigh`), never near `max_tokens`. At `low` and `medium` Sonnet often produced as many tokens as with thinking off (71 on easy tasks).
- **Cost is mostly input.** About 1,100 uncached tokens per task plus 5,000 cached ones cost more than the output did, so `xhigh` cost only 1.5x thinking-off per task ($0.0063 against $0.0042). Latency rose more: p50 went from 1.9 s to 2.9 s, p95 from 2.7 s to 5.0 s. Opus cost about twice as much as Sonnet at the same success rate.
- **Cheapest per successful task:** `sonnet-low` overall ($0.0044). On the expert tier it was `sonnet-low` ($0.0055) and `sonnet-medium` ($0.0059), both below thinking off ($0.0060), whose failures raise its cost per success.

## What went differently from the plan

- **The first 48 tasks hit a ceiling.** Every cell scored 96-100%, so 24 harder "expert" tasks were added before the remaining budget was spent. Read the expert tier as a follow-up, designed after the first results were seen.
- **The expert tier was run twice on the Sonnet cells**, to check whether one run per task was stable. Outcomes matched in 118 of 120 task pairs. The main tables use run 1 only.
- **The first pilot cached the whole prompt.** Cells that share a task then read each other's cache, so cost depended on run order. Those 15 calls ($0.20) are kept in `results/pilot-v1-whole-prompt-cache.jsonl` and counted in the spend, but no results come from them. From then on only the system prompt is cached.
- **The shorthand `$N` was accepted as well as `$stepN`.** The pilot showed the model sometimes writing `$3`, which is unambiguous. The report re-grades every stored plan with one grader version, and no main-grid result changed (`success_at_run` is kept on each row).
- **`max_tokens` went from 16,000 to 8,000 after the pilot.** No pilot output went above 600 tokens, and the smaller worst case let the cap run more calls at once. No call stopped on `max_tokens`.

## Limitations

- **Synthetic domain.** These are 72 generated tickets in one invented back office with an explicit policy and the full state in the prompt. Real tool planning, with partial information, tool results and recovery, may respond to effort differently.
- **Small samples, one day.** 24 tasks per tier and one run per task (two on the expert tier for Sonnet), all on 2026-12-11. Most CIs are wide or pinned at 100%. Apart from the expert tier with thinking off, no difference between cells here is distinguishable from noise.
- **Effort is not a token budget.** It is a hint the model applies adaptively, so a cell fixes the setting, not how much the model thinks. "Off" is Sonnet's `between_tools` at effort `high`; Opus can't turn thinking off.
- **Ceiling effects.** Strong models passed almost everything, so the experiment shows where effort stops mattering more than how much it helps on genuinely hard planning.
- **Latency** is the time of the whole request at concurrency 4, SDK retries included, from one network location. Structured outputs compile a grammar on first use, which can slow the first calls.
- **Grading** checks the end state and the rules, not whether the plan was the shortest. It does accept any valid order of steps.

## Licence

[MIT](../LICENSE). The shop, its customers and its orders are fictional.
