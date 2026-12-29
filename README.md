<div align="center">

# Patchmark

**Which AI coding assistant actually fixes your code?**

Give every model the same task. Apply each patch in an isolated container.<br>
Run the tests. Compare correctness, speed and cost over repeated runs.

[![CI](https://github.com/manglaaseem28/patchmark/actions/workflows/ci.yml/badge.svg)](https://github.com/manglaaseem28/patchmark/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB.svg)
![Status: early development](https://img.shields.io/badge/status-early%20development-orange.svg)

[Why](#why) · [How it works](#how-it-works) · [Status](#status) · [Quick start](#quick-start) · [Usage](#usage) · [Design](#design-decisions)

</div>

---

> [!NOTE]
> Patchmark is under active development. Benchmarks run end to end from the command
> line or the REST API and produce a results page. No real models have been measured yet. See
> [Status](#status).

![A results page: success rates with their uncertainty, and one square for every run](docs/images/results-page.png)

<p align="center"><sub>A results page made by <code>patchmark page</code>. These models are simulated, and two of them fail on purpose to show that wrong fixes are caught. On the page, each square opens the patch behind it.</sub></p>

## Why

A coding assistant can give a convincing explanation and clean-looking code that
still breaks your project. Seeing it work once does not settle it either: the same
model can solve a task on one run and fail it on the next.

Patchmark is built to answer practical questions:

- Does the patch fix the problem **without breaking what already worked**?
- How often does the model succeed over **repeated, independent runs**?
- What does each **successful** fix cost, in money and in time?
- Which solution do **people** prefer when they cannot see which model wrote it?

## How it works

```mermaid
flowchart LR
    T["Task<br/>code + problem + tests"] --> P["Frozen prompt"]
    P --> M1["Model A"]
    P --> M2["Model B"]
    M1 --> V["Validate patch"]
    M2 --> V
    V --> S["Docker sandbox<br/>no network, no mounts"]
    S --> E["Test results"]
    E --> R["Success rate, latency,<br/>tokens, cost"]
    E --> H["Blind human<br/>comparison"]
```

1. **Freeze the task.** Source, tests and prompt become an immutable, checksummed version.
2. **Ask each model** for a patch, several times, under identical conditions.
3. **Validate the patch** as untrusted input: allowed paths only, no changes to tests.
4. **Run the tests** in a disposable container with no network access.
5. **Compare** the results, always shown with their sample size.

### Principles

| | |
|---|---|
| **Reproducible** | Every run traces back to its task version, prompt, model settings and sandbox image. |
| **Honest** | Passing tests is evidence, not proof. Unknown costs are shown as unknown, and simulated results are labelled. |
| **Cautious** | Generated code is untrusted and never runs directly on your machine. |
| **Provider-neutral** | Models sit behind one small interface. A built-in mock provider needs no API keys. |

## Status

| Component | State |
|---|---|
| Task format and five built-in tasks | ✅ Working |
| Patch validation and Docker sandbox | ✅ Working |
| Run orchestration, retries and crash recovery | ✅ Working |
| Command line, reports and export | ✅ Working |
| Results page for sharing | ✅ Working |
| REST API | ✅ Working |
| Mock provider (no API key needed) | ✅ Working |
| Anthropic and OpenAI providers | 🧪 Tested against a simulated API only |
| Web dashboard, blind comparison | 📋 Planned |

The [roadmap](docs/roadmap.md) lists what comes next and the known gaps.

## Quick start

You need Python 3.12+, Docker and `make`. If [uv](https://docs.astral.sh/uv/) is not
installed, `make setup` puts a private copy in `.tools/`.

```bash
git clone https://github.com/manglaaseem28/patchmark.git
cd patchmark
make setup            # install dependencies
make infra            # start PostgreSQL (port 5433) and Redis (port 6380)
make sandbox-build    # build the image that runs generated code
make migrate          # create the database schema
make seed             # add the built-in tasks and mock models
make worker           # keep this running
```

In a second terminal, start a benchmark. No API key is needed:

```bash
cd patchmark && source backend/.venv/bin/activate
patchmark run --task duplicate-event-processing \
  --model mock-success --model mock-mixed --runs 4 --wait
```

Real output from a fresh install, with some rows left out:

```text
Benchmark c2a44138-aabe-40d9-a044-002f78ac25f3: 8 runs
Prevent duplicate event processing v1 — completed
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Metric                      ┃ mock-success (simulated) ┃ mock-mixed (simulated)   ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ Finished runs               │ 4 of 4                   │ 4 of 4                   │
│ Excluded runs               │ 0                        │ 0                        │
│ Success rate                │ 100% (51%–100%), n=4     │ 50% (15%–85%), n=4       │
│ Regression rate             │ 0% (0%–49%), n=4         │ 0% (0%–49%), n=4         │
│ Mean tokens                 │ 1,043, n=4               │ 1,000, n=4               │
│ Cost per success (estimate) │ unknown                  │ unknown                  │
│ Outcomes                    │ passed 4                 │ passed 2, tests_failed 2 │
└─────────────────────────────┴──────────────────────────┴──────────────────────────┘
```

These models are simulated: they replay stored patches, and `mock-mixed` gets every
second run wrong on purpose. Note the wide ranges: four runs are not enough to tell
50% from 100%.

If something does not work, run `make doctor`.

## Usage

### Look closer

```console
$ patchmark benchmark status c2a44138
Prevent duplicate event processing v1 — completed
8 completed
┏━━━━━━━━━━━━━━┳━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━┓
┃ Model        ┃ Run ┃ Status    ┃ Outcome      ┃ Attempts ┃ Detail        ┃
┡━━━━━━━━━━━━━━╇━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━┩
│ mock-mixed   │ 1   │ completed │ passed       │ 1        │ -             │
│ mock-mixed   │ 2   │ completed │ tests_failed │ 1        │ 1 of 4 failed │
│ mock-mixed   │ 3   │ completed │ passed       │ 1        │ -             │
│ mock-mixed   │ 4   │ completed │ tests_failed │ 1        │ 1 of 4 failed │
│ mock-success │ 1   │ completed │ passed       │ 1        │ -             │
│ mock-success │ 2   │ completed │ passed       │ 1        │ -             │
│ mock-success │ 3   │ completed │ passed       │ 1        │ -             │
│ mock-success │ 4   │ completed │ passed       │ 1        │ -             │
└──────────────┴─────┴───────────┴──────────────┴──────────┴───────────────┘
```

`completed` means the tests ran to a verdict. The outcome says whether they passed.

### Share the results

```bash
patchmark page ID [ID ...] --output results.html
```

This writes one self-contained file. Give it several benchmarks to compare the models
across tasks. It shows every run with its patch, also the failed ones, and it labels
simulated models.

### Commands

| Command | Purpose |
|---|---|
| `patchmark run` | Start a benchmark; repeat `--model` to compare |
| `patchmark benchmark list`, `status`, `cancel` | Follow and control benchmarks |
| `patchmark report ID --format markdown` | Compare models, ready to paste |
| `patchmark page ID ...` | Write a results page to share |
| `patchmark export ID --format json` | Every run with its patch, usage and results; also `csv` |
| `patchmark tasks list`, `import`, `verify` | Manage [benchmark tasks](docs/benchmark-tasks.md) |
| `patchmark models list`, `add` | Manage model configurations |
| `patchmark prices list`, `set` | Manage the prices behind cost estimates |
| `patchmark doctor` | Check the environment |

Add `--help` to any command for its options.

### REST API

`make api` serves the same features at `http://127.0.0.1:8000`, with interactive
documentation at [`/docs`](http://127.0.0.1:8000/docs). Keep the worker running too.

```bash
curl http://127.0.0.1:8000/api/v1/benchmarks \
  --header "Content-Type: application/json" \
  --header "Idempotency-Key: my-first-benchmark" \
  --data '{"task": "pagination", "models": ["mock-success"], "runs_per_model": 2}'
```

The reply contains the benchmark's `id`. Sending the same `Idempotency-Key` again
returns the same benchmark, so a repeated request never pays twice.

| Path under `/api/v1` | Purpose |
|---|---|
| `/tasks`, `/tasks/{id}/versions` | Read, add, describe and archive tasks |
| `/providers`, `/models`, `/prices` | Models and the prices behind cost estimates |
| `/benchmarks`, `/benchmarks/{id}/cancel` | Start, follow and cancel benchmarks |
| `/benchmarks/{id}` with `/summary`, `/runs` or `/export` | Compare models; read or download every run |
| `/runs/{id}`, also with `/artifacts` or `/evaluation` | One run: attempts, patch and test output |
| `/metrics`, `/system/status` | What the numbers mean; worker and queue state |

The API has no login and is meant for your own machine only.

### Built-in tasks

| Task | The bug |
|---|---|
| `duplicate-event-processing` | A redelivered event books a second shipment |
| `retry-classification` | Declined cards are retried forever |
| `inventory-reservation` | Concurrent reservations sell more than is in stock |
| `pagination` | Orders with equal timestamps go missing between pages |
| `event-ordering` | A late event overwrites newer data or revives a deleted customer |

`patchmark tasks verify` proves that each task's tests reject the original code and a
plausible wrong fix, and accept the reference fix.

### Real models

> [!WARNING]
> Real models cost money, and these adapters have not been run against the live APIs
> yet. Start with one run and a budget.

Copy `.env.example` to `.env`, add your key and restart the worker. Then add a model
and its current price, in USD per million tokens, from the provider's price list:

```bash
patchmark models add my-model --provider anthropic --model MODEL_ID
patchmark prices set MODEL_ID --provider anthropic --input PRICE --output PRICE
patchmark run --task pagination --model my-model --runs 1 --budget 1 --wait
```

A budget stops new requests before the estimated cost can exceed it. Without a price,
the cost is shown as unknown and no budget can be set.

### What the numbers mean

The success rate leaves out runs that say nothing about the model, such as provider
outages, and reports how many there were. Definitions and limitations are in the
[evaluation methodology](docs/evaluation-methodology.md).

## Technology

| Layer | Tools |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy, Pydantic, Alembic, Typer |
| Jobs and storage | Celery, Redis, PostgreSQL |
| Isolation | Docker |
| Quality | Pytest, Ruff, MyPy (strict) |
| Planned | React, TypeScript, Material UI |

## Project layout

```text
backend/
  patchmark/     Application package
  migrations/    Database migrations
  tests/         Test suite
benchmarks/      Built-in tasks
sandbox/         Evaluation image and the runner inside it
docs/            Methodology, task format, providers, roadmap, decisions
```

## Design decisions

The choices that shape Patchmark are written down with their trade-offs. Good
places to start:

- [PostgreSQL owns run state; Celery only carries hints](docs/decisions/0002-database-as-source-of-truth.md)
- [Runs are claimed with a lease and a fencing token](docs/decisions/0003-leases-and-fencing.md)
- [Model patches are parsed, validated and re-serialised](docs/decisions/0005-canonical-patches.md)
- [The sandbox gets no mounts and no network](docs/decisions/0006-sandbox-without-mounts.md)
- [Success rate counts only what the model is responsible for](docs/decisions/0007-outcome-attribution.md)
- [The API is local and has no login](docs/decisions/0008-local-api-without-login.md)

[See all decisions →](docs/decisions/README.md)

## Development

```bash
make test         # all tests, including real containers
make test-fast    # skip the tests that start containers
make test-docker  # only the tests that start containers
make lint         # formatting, lint rules and types
```

[CONTRIBUTING.md](CONTRIBUTING.md) explains how to propose a change. To add a model
provider, see [provider adapters](docs/provider-adapters.md).

## Security

Docker isolation reduces risk but is **not a complete security boundary** against
hostile code. Patchmark is designed for a developer running trusted tasks on their
own machine, not as a public service. [SECURITY.md](SECURITY.md) lists the known limits
and explains how to report a problem.

## License

[MIT](LICENSE)
