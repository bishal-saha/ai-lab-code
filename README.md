# ai-lab-code

Runnable code for the experiments in the **[AI Lab](https://iambishal.com/ai-lab)** on iambishal.com.

The AI Lab is where I test ideas about agents, MCP, RAG, evaluation and AI system architecture by measuring them, not just demoing them. Every experiment has one folder here, named after its lab page slug. Each folder is self-contained: its own `pyproject.toml`, its own tests, a README that explains how to reproduce it, and (once it has run) the raw results behind every number on the page.

## Experiments

| Experiment | Folder | Categories |
|---|---|---|
| [Tool Shape Benchmark: Endpoint Wrappers vs Task-Shaped MCP Tools](https://iambishal.com/ai-lab/projects/mcp-tool-shape-benchmark) | [`mcp-tool-shape-benchmark`](mcp-tool-shape-benchmark) | MCP · Evals · Agents |
| [Poisoned Ticket: Which Prompt-Injection Defences Actually Hold](https://iambishal.com/ai-lab/projects/prompt-injection-defence-benchmark) | [`prompt-injection-defence-benchmark`](prompt-injection-defence-benchmark) | AI Security · Agents · Evals |
| [Four Shapes, One Ticket: Agent Architecture Patterns, Measured](https://iambishal.com/ai-lab/projects/agent-architecture-patterns-benchmark) | [`agent-architecture-patterns-benchmark`](agent-architecture-patterns-benchmark) | AI Architecture · Agents · Evals |
| [Cut Here: RAG Chunking Strategies, Measured](https://iambishal.com/ai-lab/projects/rag-chunking-benchmark) | [`rag-chunking-benchmark`](rag-chunking-benchmark) | RAG · Evals |
| [Right Shape, Wrong Number: Structured Outputs, Measured](https://iambishal.com/ai-lab/projects/structured-output-benchmark) | [`structured-output-benchmark`](structured-output-benchmark) | Applied AI · Dev tools · Evals |
| [Judging the Judge: LLM-as-a-Judge, Calibrated](https://iambishal.com/ai-lab/projects/llm-judge-calibration-benchmark) | [`llm-judge-calibration-benchmark`](llm-judge-calibration-benchmark) | Evals · Applied AI |
| [Ticket Thirty: Context Rot Inside a Tool Loop](https://iambishal.com/ai-lab/projects/context-rot-benchmark) | [`context-rot-benchmark`](context-rot-benchmark) | Agents · AI Architecture · Evals |
| [The Bill for One Ticket: Agent Cost per Task, Measured](https://iambishal.com/ai-lab/projects/agent-cost-per-task-benchmark) | [`agent-cost-per-task-benchmark`](agent-cost-per-task-benchmark) | Agents · AI Architecture · Evals |
| [The Unhappy Path: A Production MCP Server's Failure Path, Measured](https://iambishal.com/ai-lab/projects/mcp-failure-path-benchmark) | [`mcp-failure-path-benchmark`](mcp-failure-path-benchmark) | MCP · Agents · Evals |
| [Filter Before You Rank: Multi-Tenant RAG Isolation, Measured](https://iambishal.com/ai-lab/projects/multi-tenant-rag-isolation-benchmark) | [`multi-tenant-rag-isolation-benchmark`](multi-tenant-rag-isolation-benchmark) | RAG · AI Security · Evals |
| [Leaky Output: Which Exfiltration Defences Actually Hold](https://iambishal.com/ai-lab/projects/leaky-output-exfiltration-defences) | [`agent-output-exfiltration-benchmark`](agent-output-exfiltration-benchmark) | AI Security · Evals |
| [Cheap First: Model Routing vs One Big Model, Measured](https://iambishal.com/ai-lab/projects/cheap-first-model-routing-vs-one-big-model) | [`model-routing-benchmark`](model-routing-benchmark) | AI Architecture · Evals · Applied AI |
| [Cache Hit or Miss: Prompt Layout and Prompt-Caching Cost, Measured](https://iambishal.com/ai-lab/projects/prompt-layout-prompt-caching-cost-measured) | [`prompt-caching-layout-benchmark`](prompt-caching-layout-benchmark) | AI Architecture · Evals · Agents |
| [Think Harder? Effort Level vs Accuracy on Tool-Planning Tasks](https://iambishal.com/ai-lab/projects/thinking-effort-tool-planning) | [`thinking-effort-benchmark`](thinking-effort-benchmark) | Evals · Agents |
| [Keywords Still Matter: Hybrid vs Vector-Only Retrieval, Measured](https://iambishal.com/ai-lab/projects/hybrid-vs-vector-only-retrieval-measured) | [`hybrid-retrieval-benchmark`](hybrid-retrieval-benchmark) | RAG · Evals |

## Use one folder

```bash
# Browse it on GitHub from the link on the lab page, or clone just that folder:
git clone --filter=blob:none --sparse https://github.com/bishal-saha/ai-lab-code
cd ai-lab-code
git sparse-checkout set <experiment-slug>
cd <experiment-slug>
uv sync && uv run pytest
```

No git? Every folder can be downloaded as a zip from the [Releases](https://github.com/bishal-saha/ai-lab-code/releases) page once it's tagged.

## Requirements

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Tests never need a key: they run against offline fakes. API keys are needed only to re-run an experiment against a real model, where a folder's `.env.example` asks for them. Copy it to `.env`, which is never committed.

## Reproducing a result

Each experiment commits its raw results (`results/`) and the script that turns them into the charts and tables on its page, so every published number can be traced to the episodes behind it. Re-running against a live model costs money and gives slightly different numbers each time; the folder's README says what a full run costs and how to cap it.

## Problems

Open an issue and say which experiment it's about. Questions about the experiment itself: [iambishal.com/contact](https://iambishal.com/contact).

## Licence

Code and results: [MIT](LICENSE). The write-ups stay on iambishal.com.
