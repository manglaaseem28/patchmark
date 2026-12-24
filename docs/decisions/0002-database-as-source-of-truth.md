# 0002 — PostgreSQL owns run state; Celery only carries hints

**Status:** accepted

## Context
Creating a benchmark writes to PostgreSQL and publishes to Redis. The two cannot
be committed atomically, so a crash in between can lose messages. Celery also
delivers at least once, so messages can arrive twice.

## Decision
- A Celery message is only a hint: "run X may be ready". The worker decides what
  to do by claiming the row in PostgreSQL.
- Runs are committed as `pending` first and published afterwards, best effort.
- A periodic reconciler re-publishes pending runs that are due and whose last
  publication is old, and recovers runs whose lease has expired.

We chose this over a transactional outbox because the `benchmark_runs` table
already is one: a pending row holds everything needed to publish it again.

## Consequences
- Losing Redis delays work but does not lose it.
- Duplicate messages are normal and must stay harmless. See 0003.
- Recovery latency is bounded by the reconciler interval.
