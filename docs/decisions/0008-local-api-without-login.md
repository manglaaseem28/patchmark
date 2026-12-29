# 0008 — The API is local and has no login

**Status:** accepted

## Context
One developer uses the API and the dashboard on their own machine. A login would add
accounts, sessions and password handling without protecting against anyone who can
already read the database. But any website open in the same browser can send requests
to `127.0.0.1`, and starting a benchmark can cost money.

## Decision
- `make api` listens on `127.0.0.1` only.
- A request that changes something is refused if its `Origin` is another website.
  Browsers always send `Origin` with such a request; command-line clients need not.
- Only known `Host` names are answered, so a website cannot point its own domain at
  this machine to get around the first check.
- The API never holds provider credentials. It knows only whether the worker has them.
- Hidden tests and reference patches can be uploaded but are never returned with a
  task. Test output of a run can quote the hidden tests.

## Consequences
- Everyone with an account on the machine can use the API.
- Putting it on a network needs authentication and TLS first. Changing the address is
  not enough.
