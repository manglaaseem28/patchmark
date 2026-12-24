# 0007 — Success rate counts only outcomes attributable to the model

**Status:** accepted

## Context
A provider outage or a broken Docker daemon says nothing about a model's ability.
Counting those as failures, or dropping bad patches, would both mislead.

## Decision
Every terminal run has one outcome, and each outcome is either attributable to
the model or not.

- **In the denominator:** passed, tests failed, regression, no tests collected,
  missing/malformed/rejected/unappliable patch, evaluation timeout, resource limit.
- **Excluded:** cancelled, provider errors, sandbox infrastructure errors, budget
  stops, lost workers, internal errors.

"No tests collected" counts against the model because every built-in task is
verified to collect tests with its reference solution.

## Consequences
- Metrics always show how many runs were excluded, so an unreliable provider
  cannot hide behind a high success rate.
