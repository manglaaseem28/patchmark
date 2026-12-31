# Architecture

Patchmark is one Python package with three entry points, plus a dashboard. PostgreSQL
holds all state. Everything else can stop at any moment without losing a result.

## The parts

```mermaid
flowchart LR
    B["Dashboard<br/>React"] --> A["API<br/>FastAPI"]
    C["Command line<br/>Typer"] --> D
    A --> D[("PostgreSQL<br/>all state")]
    A -. "run IDs" .-> Q[["Redis<br/>queue"]]
    C -. "run IDs" .-> Q
    Q -.-> W["Worker<br/>Celery"]
    W --> D
    W --> P["Model providers"]
    W --> S["Sandbox<br/>one container per run"]
```

| Part | Does | Never does |
|---|---|---|
| **API** | Checks input, saves plans, reads results | Import Docker or provider code, or hold API keys |
| **Worker** | Asks models, validates patches, runs tests | Trust a message: it asks the database first |
| **Sandbox** | Applies one patch and runs its tests | See the network, your files or a key |
| **Dashboard** | Shows what the API returns | Decide anything: rules live in the backend |

The API and the command line are thin. They call the same services, so a rule exists
only once.

## The life of a run

A benchmark is a plan: one task version × models × repetitions. Each repetition is a run.

```mermaid
sequenceDiagram
    participant U as You
    participant A as API
    participant D as PostgreSQL
    participant W as Worker
    participant M as Model
    participant S as Sandbox
    U->>A: start a benchmark
    A->>D: save the prompt, model settings and runs
    A->>W: run IDs, through the queue
    W->>D: claim the run (lease and token)
    W->>D: reserve the highest possible cost
    W->>M: one request
    M-->>W: answer
    W->>D: save the answer and its cost
    W->>W: parse and validate the patch
    W->>S: source, patch and hidden tests
    S-->>W: test results
    W->>D: save the outcome
```

The answer is saved **before** it is tested. If the worker stops in between, the run goes
on from there and the model is not paid twice.

### States

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> generating: claimed
    generating --> validating_patch: answered
    validating_patch --> evaluating: patch allowed
    evaluating --> completed: tests gave a verdict
    generating --> pending: retry
    evaluating --> pending: retry
    generating --> failed
    validating_patch --> failed
    evaluating --> timed_out
    completed --> [*]
    failed --> [*]
    timed_out --> [*]
```

Left out of the picture: every open state can become `cancelled`, a provider can also time
out, a sandbox failure can end a run, and an expired lease returns any active run to
`pending`. The full table is in
[`state_machine.py`](../backend/patchmark/orchestration/state_machine.py).

A state says how far a run got. The **outcome** says what that means: `completed` runs can
have passed, failed their tests or broken existing behaviour.

## What happens when something fails

| Failure | Result |
|---|---|
| Redis loses its messages | A periodic check finds waiting runs in the database and sends them again |
| A message arrives twice | Only one worker can claim a run; the other does nothing |
| A worker stops during a run | Its lease expires and the run is picked up again |
| A slow worker returns after its lease expired | Its token no longer matches, so its result is discarded |
| A provider is busy or down | Retry with growing pauses, then an outcome that is not counted against the model |
| The next request could exceed the budget | The run ends before the request is sent |
| The sandbox cannot start | Retry, then an outcome that is not counted against the model |
| A request is sent and the worker stops before the answer is saved | The request is **sent again** and may be billed twice. The first one stays on record with an unknown cost |

## Data

```mermaid
erDiagram
    direction LR
    TASK ||--|{ TASK_VERSION : "has"
    TASK_VERSION ||--o{ BENCHMARK : "is used by"
    BENCHMARK ||--|{ RUN : "plans"
    MODEL ||--o{ RUN : "is measured by"
    RUN ||--o{ ATTEMPT : "makes requests"
    RUN ||--o{ ARTIFACT : "answer, patch, log"
    RUN |o--o| EVALUATION : "is judged by"
    PRICE ||--o{ ATTEMPT : "gives a cost"
    COMPARISON }o--|| RUN : "shows as A or B"
    COMPARISON |o--o| PREFERENCE : "is judged by"
```

- **Task versions never change.** Source, hidden tests and problem are stored with a
  checksum. A correction is a new version.
- **Benchmarks freeze their input.** The prompt and every model setting are copied at the
  start, so a result can still be explained after a model was changed.
- **A comparison keeps its order.** It stores which run was A and which was B, so a
  judgement can always be traced to both solutions.
- **Costs keep their price.** Entering a new price does not change old results.

## The code

```text
backend/patchmark/
  api/            Routes, request checks, serving the dashboard
  cli/            Commands
  workers/        Celery tasks
  services/       Tasks, models, benchmarks, results, comparisons: what the entry points call
  orchestration/  The life of a run. store.py makes every state change
  providers/      One adapter per model provider
  patches/        Parse and validate a diff
  sandbox/        Start a container and read its result
  evaluators/     Turn test results into an outcome
  analytics/      Metrics and confidence intervals
  reports/        The results page
  models/         Database tables
  schemas/        Input formats
frontend/src/
  api/            Types generated from the API, and every query
  lib/            Wording, number formats, the diff parser
  components/     Charts, tables, code views
  pages/          One file per page
sandbox/          The image and the program that runs inside it
```

Two checks keep this honest. A
[test](../backend/tests/unit/test_architecture.py) fails if the API can reach Docker or a
provider library. CI fails if the dashboard's types no longer match the API.

## Add something

| To add | Start at |
|---|---|
| A task | [Benchmark tasks](benchmark-tasks.md); no code needed |
| A provider | [Provider adapters](provider-adapters.md) |
| A metric | [`analytics/metrics.py`](../backend/patchmark/analytics/metrics.py): one function. Reports, exports, the API and the dashboard pick it up |
| An endpoint | `api/routes/`, then `make api-types` for the dashboard |

The [decisions](decisions/README.md) explain why the parts look like this.
