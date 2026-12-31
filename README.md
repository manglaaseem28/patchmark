<div align="center">

<img src="frontend/public/logo.svg" width="72" alt="">

# Patchmark

**Which AI coding assistant actually fixes your code?**

Give every model the same bug. Run each patch against hidden tests in a sealed container.<br>
See who fixed it, how often, and at what cost.

[![CI](https://github.com/manglaaseem28/patchmark/actions/workflows/ci.yml/badge.svg)](https://github.com/manglaaseem28/patchmark/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-257de0.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-257de0.svg)
![TypeScript](https://img.shields.io/badge/typescript-strict-257de0.svg)
![Status: early development](https://img.shields.io/badge/status-early%20development-orange.svg)

[Quick start](#quick-start) · [Tour](#a-short-tour) · [How it works](#how-it-works) · [Status](#status) · [Documentation](docs/README.md)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.webp">
  <img src="docs/images/overview-light.webp" alt="The dashboard: the success rate of four models with its uncertainty, and the results for each task">
</picture>

<sub>These four models are simulated, and two of them fail on purpose to show that wrong fixes are caught.<br>No real models have been measured yet.</sub>

</div>

## Why

A coding assistant can explain a fix convincingly and still break your project. Watching
it work once does not settle it: the same model can solve a task on one run and fail it
on the next.

Patchmark answers the practical questions:

- Does the patch fix the problem **without breaking what already worked**?
- How often does it work over **repeated, independent runs**?
- What does each **successful** fix cost, in money and in time?
- Which code would **people** rather keep, when they do not know who wrote it?

## Quick start

You need Docker, Python 3.12+, Node.js 22.22+ and `make`. You do not need an API key.

```bash
git clone https://github.com/manglaaseem28/patchmark.git
cd patchmark
make install    # once: dependencies, database, sandbox image, dashboard
make start      # every time; Ctrl-C stops it
```

Open <http://127.0.0.1:8000>, select **New benchmark**, choose a few simulated models and
start. If something does not work, run `make doctor`.

## A short tour

<table>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/new-benchmark-dark.webp">
        <img src="docs/images/new-benchmark.webp" alt="The form for a new benchmark">
      </picture><br>
      <b>Know the cost first.</b> Before anything runs, you see the highest possible cost and how much that many runs can prove.
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/task-dark.webp">
        <img src="docs/images/task.webp" alt="A task with its problem and source code">
      </picture><br>
      <b>Realistic bugs.</b> Each task is a small project with a real kind of bug. Models see the code, not the tests that judge them.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/benchmark-dark.webp">
        <img src="docs/images/benchmark.webp" alt="The results of a benchmark">
      </picture><br>
      <b>Honest results.</b> Every rate comes with its 95% range. Every run is a square that you can open.
    </td>
    <td valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/run-dark.webp">
        <img src="docs/images/run.webp" alt="One failed run with its patch">
      </picture><br>
      <b>Evidence, not scores.</b> Read the exact patch, each failed test, the full answer, and the settings behind it.
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/blind-comparison-dark.webp">
        <img src="docs/images/blind-comparison.webp" alt="Two solutions side by side, called A and B">
      </picture><br>
      <b>Your judgement, without the brand.</b> Tests cannot say which code you would rather maintain. Choose between two solutions first, and find out who wrote them after.
    </td>
  </tr>
</table>

You can also use the [command line](docs/command-line.md) or the
[REST API](docs/api.md), and share results as [one HTML file](docs/dashboard.md#share-the-results).

## How it works

```mermaid
flowchart LR
    T["Task<br/>code + problem"] --> M1["Model A"]
    T --> M2["Model B"]
    M1 --> V["Check<br/>the patch"]
    M2 --> V
    V --> S["Sandbox<br/>hidden tests, no network"]
    S --> R["Success rate,<br/>time, cost"]
    R ~~~ space[" "]
    style space fill:none,stroke:none
```

1. **Freeze the task.** Code, tests and prompt become a version that never changes.
2. **Ask each model** for a patch, several times, with the same prompt.
3. **Check the patch.** It is untrusted: only allowed files, and never the tests.
4. **Run the hidden tests** in a new container without network access.
5. **Compare** the results, always with their sample size.

| Principle | What it means here |
|---|---|
| **Reproducible** | Every run records its task version, prompt, model settings and sandbox image |
| **Honest** | Unknown costs stay unknown, outages do not count against a model, and simulated results are labelled |
| **Cautious** | Generated code never runs directly on your machine |
| **Fault-tolerant** | A run survives a crashed worker, and an answer that was saved is not paid for twice |

### Built-in tasks

| Task | The bug |
|---|---|
| `duplicate-event-processing` | A redelivered event books a second shipment |
| `retry-classification` | Declined cards are retried forever |
| `inventory-reservation` | Concurrent reservations sell more than is in stock |
| `pagination` | Orders with equal timestamps go missing between pages |
| `event-ordering` | A late event overwrites newer data or revives a deleted customer |

For each task, `make verify-tasks` proves that the tests reject the original code and a
plausible wrong fix, and accept a correct one. You can [add your own](docs/benchmark-tasks.md).

### Real models

> [!WARNING]
> Real models cost money. The Anthropic and OpenAI adapters have only been tested against
> a simulated API so far. Start with one run and a small budget.

Put your key in `.env`, then add the model and its price on the **Models** page. The
[dashboard guide](docs/dashboard.md#add-a-real-model) shows the steps.

## Status

| Part | State |
|---|---|
| Dashboard, command line and REST API | ✅ Working |
| Five built-in tasks, patch checks and Docker sandbox | ✅ Working |
| Retries, budgets, cancellation and crash recovery | ✅ Working |
| Reports, exports and a results page to share | ✅ Working |
| Blind comparison by people | ✅ Working |
| Anthropic and OpenAI | 🧪 Tested against a simulated API only |
| Results for real models | ⏳ Next |

The [roadmap](docs/roadmap.md) has the details and the known gaps.

## Documentation

| I want to… | Read |
|---|---|
| use the dashboard | [Dashboard guide](docs/dashboard.md) |
| work from a terminal or script | [Command line](docs/command-line.md) · [REST API](docs/api.md) |
| understand the numbers | [Evaluation methodology](docs/evaluation-methodology.md) |
| add a task or a provider | [Benchmark tasks](docs/benchmark-tasks.md) · [Provider adapters](docs/provider-adapters.md) |
| know how it is built | [Architecture](docs/architecture.md) · [Security](docs/security.md) |

### Decisions worth reading

The choices that shape Patchmark are written down with their trade-offs:

- [PostgreSQL owns run state; the queue only carries hints](docs/decisions/0002-database-as-source-of-truth.md)
- [Runs are claimed with a lease and a fencing token](docs/decisions/0003-leases-and-fencing.md)
- [Model patches are parsed, checked and written again](docs/decisions/0005-canonical-patches.md)
- [The sandbox gets no mounts and no network](docs/decisions/0006-sandbox-without-mounts.md)
- [Success rate counts only what the model is responsible for](docs/decisions/0007-outcome-attribution.md)
- [People compare solutions without knowing the models](docs/decisions/0009-blind-comparison.md)

[All decisions →](docs/decisions/README.md)

## Development

| Layer | Tools |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy, Pydantic, Alembic, Typer |
| Dashboard | React, TypeScript, Material UI, TanStack Query, Vite |
| Jobs and storage | Celery, Redis, PostgreSQL |
| Isolation | Docker |
| Quality | Pytest, Ruff, MyPy (strict), Vitest, Biome |

```bash
make test             # backend tests, including real containers
make lint             # backend format, lint rules and types
make dashboard-check  # the same for the dashboard
make help             # everything else
```

Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) explains how.

## Security

Docker reduces risk but is **not a complete security boundary** against hostile code. Run
Patchmark on your own machine with tasks you trust, not as a public service.
[Security](docs/security.md) explains the protection and its limits.
[SECURITY.md](SECURITY.md) says how to report a problem.

## License

[MIT](LICENSE)
