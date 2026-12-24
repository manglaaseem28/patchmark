# Patchmark

A local workbench for evaluating AI coding assistants on real software
engineering tasks. Patchmark gives each model the same frozen task, applies the
patch it proposes inside an isolated container, runs the tests, and reports
correctness, latency, token use and cost across repeated runs.

> **Status: early development.** Nothing here is usable end to end yet.

| Area | State |
|---|---|
| Database schema and migrations | Done |
| Task manifest validation | Done |
| Patch parsing and path policy | Done |
| Docker sandbox, orchestration, providers | In progress |
| REST API, CLI, dashboard | Planned |

Design decisions are recorded in [docs/decisions](docs/decisions/README.md).

## Development

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
docker compose up -d --wait       # PostgreSQL on 5433, Redis on 6380
cd backend
uv sync
uv run alembic upgrade head
uv run pytest
uv run ruff check . && uv run mypy
```

## License

[MIT](LICENSE)
