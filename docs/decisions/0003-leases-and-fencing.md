# 0003 — Runs are claimed with a lease and a fencing token

**Status:** accepted

## Context
Two workers can receive the same message, and a worker can die or stall mid-run.

## Decision
- Claiming is a single conditional `UPDATE` that sets a random `claim_token` and
  a `lease_expires_at`. Only one worker can win it.
- Every later write by the worker checks the token. A worker that stalled and
  lost its lease fails that check and discards its result.
- The lease is renewed at each state transition, sized for the next step.
- A model response is committed before evaluation starts. A recovered run that
  already has a response resumes at validation and does not call the model again.

## Consequences
- If a worker dies after the provider accepted a request but before the response
  was committed, the request **is sent again** and may be billed twice. The first
  attempt stays on record as `abandoned` with unknown usage. We do not claim
  exactly-once external calls.
- Runs claimed too many times fail as `worker_lost` instead of looping forever.
