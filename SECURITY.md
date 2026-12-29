# Security

## Report a problem

Please do not describe a vulnerability in a public issue. Use **Report a
vulnerability** on the repository's Security tab. If that button is not there, open an
issue that only asks for a private way to get in touch.

Patchmark is an early project without formal releases. Fixes go to the `main` branch.

## What to report

- Generated code that reaches the host, the network or another run
- A patch that changes files the task protects
- An API key that appears in a log, a database row, a report, an export or an API response
- A website that can start or change something through the local API
- Hidden tests or reference solutions that reach a prompt or an export

## Known limits

[docs/security.md](docs/security.md) explains what is protected and how. In short:

- Docker reduces risk but is not a complete security boundary. Run Patchmark on your
  own machine with tasks you trust, not as a public service.
- Generated code runs in the same process as the tests, so hostile code could forge
  its own test results. Patchmark measures cooperative models. See
  [the sandbox decision](docs/decisions/0006-sandbox-without-mounts.md).
- The REST API has no login. It listens on your own machine only and refuses changes
  from other websites. Do not put it on a network. See
  [the API decision](docs/decisions/0008-local-api-without-login.md).
- PostgreSQL uses a fixed development password and Redis has none. Both only listen on
  your own machine.
