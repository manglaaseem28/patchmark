# Benchmark tasks

A task is a directory:

```text
my-task/
  task.yaml          Description, problem statement and evaluation settings
  source/            The code the model sees and changes
  evaluation/        Hidden tests, never shown to a model
  mock/
    success.patch    Reference solution
    incorrect.patch  A plausible but wrong solution
```

`mock/` is only used by the mock provider and by `tasks verify`. It is never put in
a prompt, a report or an export.

## task.yaml

```yaml
id: my-task                   # lowercase words joined by hyphens
name: Fix the thing
language: python
difficulty: medium            # easy, medium or hard
category: bug_fixing
version: 1
tags: [example]
description: One sentence for people browsing tasks.
problem_statement: |
  What is wrong, as a colleague would describe it.
expected_behavior: |
  Everything the hidden tests check. Models should not have to guess.
visible_test_instructions: Optional hints about constraints.
allowed_paths: [src/]
evaluation:
  command: [pytest, tests/target]
  regression_command: [pytest, tests/regression]   # optional
  timeout_seconds: 60                              # for each command
resources:
  cpu_limit: 1
  memory_mb: 512
```

Categories: `bug_fixing`, `feature_implementation`, `refactoring`,
`performance_optimization`, `error_handling`, `concurrency`, `api_development`,
`database_operations`, `testing`, `security_improvement`.

- `source/src` is on the import path, so `source/src/shop/cart.py` is `shop.cart`.
- Commands may only run `pytest` on relative paths, with `-q`, `-v` or `-x`.
- Only the standard library and pytest are available in the sandbox.
- Files are text, at most 200 KB each and 2 MB in total.

## Workflow

```bash
patchmark tasks verify path/to/my-task
patchmark tasks import path/to/my-task
```

`verify` proves that the tests work: the unchanged code must fail the target tests
and pass the regression tests, the reference patch must pass everything, and the
incorrect patch must be caught.

Imported versions never change. To edit a task, increase `version` and import it
again; earlier benchmarks keep pointing at the version they used.
