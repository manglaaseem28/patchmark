# 0005 — Model patches are parsed, validated and re-serialised

**Status:** accepted

## Context
Validating a patch with one parser and applying it with another invites
disagreement between them: a path the validator misses may still be applied.
Models also often miscount lines in `@@` headers while the edit itself is fine.

## Decision
- We parse the diff into a small structure, validate that structure, and write a
  new canonical diff from it. Only the canonical diff reaches `git apply`.
- Hunk line counts are recomputed. When this changes a header, the evaluation
  records `hunk_headers_repaired` so the leniency is visible.
- Context and removed lines must still match the source exactly.
- Renames, copies, mode changes, symlinks and binary patches are rejected.

## Consequences
- Models are judged on their code change more than on line arithmetic. Anyone who
  wants strict formatting can filter on `hunk_headers_repaired`.
- Rename support needs explicit work in the parser.
