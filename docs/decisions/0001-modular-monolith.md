# 0001 — Modular monolith, synchronous SQLAlchemy, no repository layer

**Status:** accepted

## Context
One developer runs and maintains this on one machine. The API, the worker and
the CLI need the same business rules.

## Decision
- One Python package, `patchmark`, with three entry points: API, worker, CLI.
- Business rules live in `services/` and `orchestration/`. Routes and CLI
  commands translate input and output only.
- SQLAlchemy is used synchronously everywhere. FastAPI runs sync routes in a
  thread pool, and Celery is synchronous anyway, so an async session would mean
  two ways of talking to the database for no measurable gain at this scale.
- There is no `repositories/` package. A SQLAlchemy `Session` already is a unit
  of work, and wrapping it would add a layer that only forwards calls.

## Consequences
- The API process must never import the Docker runner. This is a convention
  backed by a test (`tests/unit/test_architecture.py`), not a process boundary.
- Very high API concurrency would need a rethink. That is not a current goal.
