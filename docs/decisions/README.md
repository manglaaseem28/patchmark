# Architecture decision records

Each record states the context, the decision, and what it costs us. Add a new
record rather than rewriting an old one; mark superseded records as such.

| # | Decision |
|---|---|
| [0001](0001-modular-monolith.md) | Modular monolith, synchronous SQLAlchemy, no repository layer |
| [0002](0002-database-as-source-of-truth.md) | PostgreSQL owns run state; Celery only carries hints |
| [0003](0003-leases-and-fencing.md) | Runs are claimed with a lease and a fencing token |
| [0004](0004-snapshots-in-database.md) | Task snapshots live in the database and are immutable |
| [0005](0005-canonical-patches.md) | Model patches are parsed, validated and re-serialised |
| [0006](0006-sandbox-without-mounts.md) | The sandbox receives its workspace on stdin, with no mounts |
| [0007](0007-outcome-attribution.md) | Success rate counts only outcomes attributable to the model |
| [0008](0008-local-api-without-login.md) | The API is local and has no login |
| [0009](0009-blind-comparison.md) | People compare solutions without knowing the models |
