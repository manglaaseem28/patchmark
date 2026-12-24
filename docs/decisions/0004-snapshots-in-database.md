# 0004 — Task snapshots live in the database and are immutable

**Status:** accepted

## Context
A run must be traceable to the exact source and tests it was evaluated against.

## Decision
- A task version stores its manifest, source files, evaluation files and mock
  fixtures as JSONB, plus a SHA-256 checksum over all of them.
- Versions are immutable from creation, not just from first use. A database
  trigger rejects updates.
- Editing descriptive metadata (name, tags, difficulty) changes the task, not a
  version. Editing anything that affects evaluation creates a new version.

## Consequences
- Workers need no access to the `benchmarks/` directory.
- Snapshots are limited to small text files (see `schemas/manifest.py`). Large
  repositories would need Git references or object storage.
