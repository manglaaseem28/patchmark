# Working on Patchmark

Patchmark evaluates AI coding assistants: it sends each model the same task, applies
the patch in a sandbox, runs hidden tests and compares repeated runs. See
[README.md](README.md) for usage and [docs/roadmap.md](docs/roadmap.md) for what to
do next.

## Architecture

One Python package, `backend/patchmark`, used by the API, the CLI and the Celery worker,
and a React dashboard in `frontend`. [docs/architecture.md](docs/architecture.md) explains
how they work together.

| Package | Responsibility |
|---|---|
| `schemas`, `models` | Input validation; database tables |
| `services` | Tasks, models, benchmarks, results, comparisons. Entry points call these |
| `orchestration` | Run lifecycle. `store.py` makes every state change |
| `providers` | One adapter per model API |
| `patches`, `sandbox`, `evaluators` | Validate, execute and judge a patch |
| `analytics` | Metric definitions and statistics |
| `reports` | Wording and the results page. Escape model output: it is untrusted |
| `api`, `cli`, `workers` | Entry points. No business rules. `api` must not import Docker or provider SDKs |
| `frontend/src` | The dashboard. It shows what the API returns and holds no business rules |

Read [docs/decisions](docs/decisions/README.md) before changing orchestration, patch
handling or the sandbox. Record significant new decisions there.

## Commands

`make help` lists everything. Before every commit: `make lint` and `make test`. For the
dashboard: `make dashboard-check`, and `make api-types` after changing the API.

## Rules

- **Tests:** new behaviour needs a test. Use the real PostgreSQL fixtures instead of
  mocking the database. Tests must not call live provider APIs.
- **Dashboard:** types come from the API; never edit `schema.d.ts`. Model output is
  untrusted: show it as text, never as HTML. Blue and red only mean passed and failed.
- **State changes** go through `RunStore`. Lock the benchmark row before its runs.
- **Migrations:** never edit one that has been pushed. Add a new one with
  `uv run alembic revision --autogenerate --rev-id NNNN -m "..."` and test the downgrade.
- **Security:** generated code only runs in the sandbox. Do not add mounts, network
  access or capabilities. Never log or store credentials, prompts or source code in
  logs. Hidden tests and `mock/` patches must never reach a prompt or an export.
- **Blindness:** before a judgement is saved, the API must not return anything that says
  which model wrote a solution ([ADR 0009](docs/decisions/0009-blind-comparison.md)).
- **Honesty:** unknown costs stay unknown, simulated results stay labelled, and every
  metric shows its sample size.
- **Git:** small commits with `feat:`, `fix:`, `docs:`, `test:`, `chore:` or `ci:`.
  No force pushes. Never commit `.env`.
