# 0006 — The sandbox receives its workspace on stdin, with no mounts

**Status:** accepted

## Context
Bind mounts expose host paths to untrusted code and behave differently across
Docker Desktop, Rancher Desktop and Linux.

## Decision
- The worker pipes one JSON document (files, patch, commands) into the container.
  A small runner baked into the image writes it to a tmpfs workspace, applies the
  patch, restores protected files, runs pytest and prints one JSON result.
- The container has no network, no mounts, no capabilities, a read-only root
  filesystem and a non-root user.
- The result line carries a random nonce. The runner marks itself non-dumpable so
  test code running as the same user cannot read the nonce from `/proc`.

## Consequences
- Workspaces must fit in memory.
- Generated code runs **inside the pytest process**, so hostile code could still
  forge test results. This harness measures cooperative models; it is not an
  anti-cheating system. See [Security](../security.md).
