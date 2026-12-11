# Cheap First: Model Routing vs One Big Model, Measured

> Code and raw results for **[Cheap First: Model Routing vs One Big Model, Measured](https://iambishal.com/ai-lab/projects/model-routing-benchmark)** in the AI Lab on iambishal.com.
> Read the page first; this folder is its runnable companion.

| | |
|---|---|
| Type | AI Lab experiment |
| Tested with | Python 3.12 · anthropic 2.20.0 · claude-haiku-5-5 and claude-opus-5-5 · last verified 2026-12-11 |
| Run | `uv run cheap-first --dry-run` (offline) · `uv run --env-file .env cheap-first [--tier 2] --repeats 1 --max-usd 1.40` (live) |
| Tests | `uv run pytest` (no key needed) |
| Keys | `ANTHROPIC_API_KEY`, only for a live run: see `.env.example` |
| Results | [`RESULTS.md`](RESULTS.md), generated from [`results/results.json`](results/results.json) |

## The question

For a realistic mixed workload, how do three ways of choosing a model compare on task success and cost per task?

| Arm | What it does |
|---|---|
| `large` | always the large model (Claude Opus 5.5) |
| `small` | always the small model (Claude Haiku 5.5) |
| `cascade` | the small model first; a deterministic validator checks its reply **without the answer key**; on a validator failure the same prompt goes to the large model, whose reply is final |

Measured per arm: success rate, mean cost per task, cost per successful task, escalation rate, p50/p95 latency, and the cascade's break-even escalation rate against always-large. Confidence intervals are bootstraps over tasks with a fixed seed.

## The workload

Two tiers, run and reported separately. All grading is programmatic; there is no LLM judge.

- **Tier 1 (easy)**: 120 tasks, seed 2027, [`tasks.py`](src/route/tasks.py) → [`tasks/tasks.json`](tasks/tasks.json), half easy and half hard in each kind. This was the first run. It turned out too easy to separate the models, and its results are kept exactly as recorded.
- **Tier 2 (hard)**: 60 tasks, seed 2028, [`tasks2.py`](src/route/tasks2.py) → [`tasks/tasks_tier2.json`](tasks/tasks_tier2.json), built to separate the models and described below the tier 1 table. It was calibrated in a 12-task pilot.

### Tier 1

| Kind | Tasks | Validator (key-free, what the cascade sees) | Grader (the truth) |
|---|---|---|---|
| `extract`: six fields from an invoice email to JSON. Hard ones add a replaced invoice id, a removed line item, a cc address, a due date moved by N days, a total built from subtotal, discount and shipping | 45 | JSON object, exact keys, types, ISO date, invoice id / customer / email present in the document | every field equal to the key |
| `math`: word problems with a whole-number answer. Hard ones: inclusion-exclusion counts, calendar spans, step-wise rounding, modular powers, work rates | 45 | a final `ANSWER: <integer>` line | the number equals the key |
| `code`: a short Python function from a spec ([`code_specs.py`](src/route/code_specs.py), 30 specs) | 30 | code block compiles, defines the function, passes the 2 public examples | passes every hidden test (edge cases + 12 generated), in a subprocess with a timeout |

### Tier 2

| Kind | Tasks | Validator v2 (key-free) | Grader |
|---|---|---|---|
| `extract2`: a purchase invoice to nested JSON (bill-to object, line array). It has a volume discount, tax-exempt services, conditional shipping tax, a backordered line and a removed line, a store credit next to a credit memo for a voided invoice, Net-N payment terms, and a parent company's account | 20 | Schema. Every sku and quantity must match the document. Unit prices must follow the volume rule. Line totals, subtotal, tax on the stated base and the total must reconcile. The invoice id and account must appear in the document | every field and line equal to the key |
| `math2`: payroll with weekly overtime, a tiered electricity bill with a meter rollover, a round-trip fuel cost with unit conversion, a loan balance with monthly rounding, a cart with 3-for-2, a conditional coupon and a gift card | 25 | The intermediate values the reply reports must lead to its final answer by the stated rules | the final value equals the key |
| `code2`: 15 functions with edge cases hidden in the spec ([`code_specs2.py`](src/route/code_specs2.py)): semver, CSV, glob, an expression parser, paths, business days, money formatting, and others | 15 | the 3 public examples | every hidden test |

The validators see the task's `facts`, meaning what the document states outright, but never the key. A consistent reply built on a wrong reading passes them: the voided invoice id, the parent account, a billed backordered line, per-period overtime, a meter read without its rollover, a one-way trip. The report gives each validator's precision and recall against the grader.

The validator is the design choice that decides what a cascade can catch. A well-formed wrong answer (the replaced invoice id, an off-by-one count) passes it and is never escalated; the report counts how often that happened.

## What's here

| File | What it does |
|---|---|
| [`src/route/tasks.py`](src/route/tasks.py), [`code_specs.py`](src/route/code_specs.py) | tier 1 task generator; reference solutions for the code tasks |
| [`src/route/tasks2.py`](src/route/tasks2.py), [`code_specs2.py`](src/route/code_specs2.py), [`grading2.py`](src/route/grading2.py) | tier 2 generator, code specs, v2 validators and graders |
| [`src/route/grading.py`](src/route/grading.py) | tier 1 validators, graders, the code test harness (`python -I`, timeout, CPU and memory limits, sockets patched off; a guard, not a security sandbox) |
| [`src/route/models.py`](src/route/models.py) | `ClaudeModel` (official `anthropic` SDK) and `FakeModel` (offline, deterministic) |
| [`src/route/pricing.py`](src/route/pricing.py) | prices, source URL, per-call cost and worst-case cost |
| [`src/route/budget.py`](src/route/budget.py) | the cap: reserve worst case before every call, settle to `response.usage`, ledger |
| [`src/route/arms.py`](src/route/arms.py) | the three arms |
| [`src/route/run.py`](src/route/run.py) | CLI: `--dry-run`, `--pilot`, `--estimate`, `--spend`, resumable full runs |
| [`src/route/report.py`](src/route/report.py) | statistics, `results/results.json`, `RESULTS.md` |
| `results/` | tier 1 `rows.jsonl` + `pilot.jsonl`, tier 2 `tier2_rows.jsonl` + `tier2_pilot.jsonl` (every job, every call, reply text), `spend.jsonl` (the ledger, both tiers), `runs.jsonl`, `results.json` |

## The cap

Every live call is gated: before it is sent, its worst case (an upper bound on input tokens at the dearest input rate, plus `max_tokens` at the output price, which covers thinking) is reserved, and the call is refused if spent + reserved + worst case would pass the cap. After it returns, the actual cost from `response.usage` is recorded in `results/spend.jsonl`. A run's cap is `min(--max-usd, 5.00 - ledger total)`, so pilots and reruns all count against one USD 5.00 limit. A refused job is not recorded; the next run resumes it.

## Run it

```bash
uv sync
uv run pytest                          # offline, no key
uv run cheap-first --dry-run           # the fake model through every arm, $0
cp .env.example .env                   # add ANTHROPIC_API_KEY for a live run
uv run --env-file .env cheap-first --pilot --max-usd 0.50
uv run cheap-first --estimate          # full-run cost from the pilot's measured costs
uv run --env-file .env cheap-first --repeats 1 --max-usd 1.40
uv run --env-file .env cheap-first --tier 2 --pilot --max-usd 0.45
uv run cheap-first --tier 2 --estimate
uv run --env-file .env cheap-first --tier 2 --repeats 1 --max-usd 1.10
uv run python -m route.report          # results/results.json + RESULTS.md
```

A rerun appends to `results/`; move the folder aside first to start clean (the ledger then starts at zero too).

**Cost of a rerun:** the 2026-12-11 runs spent $4.275989 in all (ledger, `results/spend.jsonl`, both tiers).
- Tier 1: $2.492779, made up of the pilot ($0.0968) and 3 repeats of 120 tasks × 3 arms ($2.3960, about $0.80 per repeat).
- Tier 2: $1.783210, made up of the pilot ($0.1887) and 2 repeats of 60 tasks × 3 arms ($1.5945, about $0.80 per repeat).

Almost all of it is the always-large arm. Expect about the same at today's prices, and cap each run with `--max-usd`. Leave headroom above the expected cost, because each in-flight call reserves its worst case (about $0.17 per Opus 5.5 call).

## Licence

MIT, see the repository's [LICENSE](../LICENSE). Author: Bishal Saha.
