<div align="center">

# Patchmark

**Which AI coding assistant actually fixes your code?**

Give every model the same task. Apply each patch in an isolated container.<br>
Run the tests. Compare correctness, speed and cost over repeated runs.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB.svg)
![Status: early development](https://img.shields.io/badge/status-early%20development-orange.svg)

[Why](#why) · [How it works](#how-it-works) · [Status](#status) · [Quick start](#quick-start) · [Design](#design-decisions)

</div>

---

> [!NOTE]
> Patchmark is under active development. The benchmark engine works end to end, but
> there is no command-line tool or dashboard to drive it yet. See [Status](#status).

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
| Database schema and migrations | ✅ Working |
| Task format and validation | ✅ Working |
| Patch parsing and path rules | ✅ Working |
| Docker sandbox and test evaluation | ✅ Working |
| Run orchestration, retries and recovery | ✅ Working |
| Mock provider (no API key needed) | ✅ Working |
| Anthropic and OpenAI providers | 🧪 Tested against a simulated API only |
| REST API and command-line tool | 📋 Planned |
| Web dashboard and blind comparison | 📋 Planned |
| Built-in benchmark tasks | 📋 Planned |

## Quick start

You need Python 3.12+, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
git clone https://github.com/manglaaseem28/patchmark.git
cd patchmark
docker compose up -d --wait     # PostgreSQL on 5433, Redis on 6380
docker build -t patchmark-sandbox-python:3.13 sandbox

cd backend
uv sync                         # install dependencies
uv run alembic upgrade head     # create the database schema
uv run pytest                   # run all tests, including real containers
uv run pytest -m "not docker"   # skip the tests that start containers
```

The ports differ from the PostgreSQL and Redis defaults so Patchmark can run next
to databases you already have.

## Technology

| Layer | Tools |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy, Pydantic, Alembic |
| Jobs and storage | Celery, Redis, PostgreSQL |
| Frontend (planned) | React, TypeScript, Vite, Material UI |
| Isolation | Docker |
| Quality | Pytest, Ruff, MyPy (strict) |

## Project layout

```text
backend/
  patchmark/     Application package
  migrations/    Database migrations
  tests/         Test suite
sandbox/         Evaluation image and the runner inside it
docs/decisions/  Why things are built the way they are
```

## Design decisions

The choices that shape Patchmark are written down with their trade-offs. Good
places to start:

- [PostgreSQL owns run state; Celery only carries hints](docs/decisions/0002-database-as-source-of-truth.md)
- [Runs are claimed with a lease and a fencing token](docs/decisions/0003-leases-and-fencing.md)
- [Model patches are parsed, validated and re-serialised](docs/decisions/0005-canonical-patches.md)
- [The sandbox gets no mounts and no network](docs/decisions/0006-sandbox-without-mounts.md)
- [Success rate counts only what the model is responsible for](docs/decisions/0007-outcome-attribution.md)

[See all decisions →](docs/decisions/README.md)

## Security

Docker isolation reduces risk but is **not a complete security boundary** against
hostile code. Patchmark is designed for a developer running trusted tasks on their
own machine, not as a public service.

## License

[MIT](LICENSE)
