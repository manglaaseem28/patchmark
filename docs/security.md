# Security

Patchmark runs code that nobody has read. This page says what is protected, how, and
where the protection ends. To report a problem, see [SECURITY.md](../SECURITY.md).

**The short version:** run Patchmark on your own machine, with tasks you trust. It is not
a public service, and Docker is not a perfect wall.

## What is protected

| What | From whom |
|---|---|
| Your machine and network | Code written by a model |
| Your API keys | Generated code, logs, exports, the browser |
| Hidden tests and reference solutions | The models that are measured |
| Your money | Repeated requests, runaway retries, other websites |
| The results | Patches that change the tests |

## From answer to verdict

```mermaid
flowchart LR
    M["Model answer<br/>untrusted"] --> P["Parse into<br/>a small structure"]
    P --> C["Check against<br/>the task's rules"]
    C --> R["Write a new,<br/>clean diff"]
    R --> S["Container<br/>without network"]
    S --> V["Results,<br/>size limited"]
```

**The patch.** The model's text never reaches `git apply`. Patchmark parses it, checks the
result and writes a new diff from it. Refused are:

- paths outside the folders that the task allows, and paths that leave the workspace
- changes to the hidden tests
- renames, symbolic links, mode changes and binary files
- patches with too many files or bytes

**The container.** Each run gets a new one, which is removed afterwards:

| Setting | Effect |
|---|---|
| `--network=none` | No connection to anything |
| No mounts | Files go in through standard input, so no path of your machine is visible |
| `--read-only`, small in-memory folders marked `noexec` | Nothing to change, little to fill |
| `--user=10001`, `--cap-drop=ALL`, `no-new-privileges` | No administrator rights, and no way to get them |
| Memory, processor, process and time limits | An endless loop or a fork bomb ends itself |
| Output limits | A flood of output cannot fill the worker's memory |

The Docker socket is never given to a container. Only the worker talks to Docker; the API
cannot, and a test checks that.

**The verdict.** Protected files are written again after the patch was applied. The result
carries a random code that the tested program does not get.

## Keys and private data

- Keys come from `.env`, which is ignored by Git. Only the worker and `patchmark doctor`
  read them.
- The API and the dashboard only know **whether** a key is set.
- Logs contain IDs, times and categories. They leave out prompts, source code, answers and
  the values in failed database statements.
- Tests, reference solutions and keys are never part of a prompt or an export. The test
  output of a run can quote the hidden tests, so treat it as you would treat the tests.

## The local API

There is no login, because everything runs as you on your machine
([decision](decisions/0008-local-api-without-login.md)). But a website open in the same
browser could try to reach it, and starting a benchmark can cost money. Therefore:

- the API listens on `127.0.0.1` only
- changes from another website are refused, by their `Origin`
- unknown `Host` names are refused, which stops a website from pointing its own name at
  your machine

The dashboard shows model output as text. As a second barrier, its content security policy
only allows scripts that ship with it.

## Known limits

- **Docker is not a complete boundary.** A flaw in the kernel or in Docker could let code
  out. Use a virtual machine for tasks you do not trust.
- **Hostile code can fake a pass.** Generated code runs in the same process as the tests.
  Patchmark measures models that try to help; it does not catch cheating.
- **Models see the source.** A task's code is sent to the provider. Do not use code you may
  not share.
- **The database has a fixed password** and Redis has none. Both listen on your machine only.
- **A network needs more.** Before anyone else can reach the API it needs a login and TLS.
