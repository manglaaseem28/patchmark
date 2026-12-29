# Command line

Everything the dashboard does also works from a terminal. Activate the environment
first, and keep the worker running (`make start` or `make worker`):

```bash
source backend/.venv/bin/activate
patchmark --help
```

## Run a benchmark

```bash
patchmark run --task duplicate-event-processing \
  --model mock-success --model mock-mixed --runs 4 --wait
```

Real output, with some rows left out:

```text
Benchmark c2a44138-aabe-40d9-a044-002f78ac25f3: 8 runs
Prevent duplicate event processing v1 — completed
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Metric                      ┃ mock-success (simulated) ┃ mock-mixed (simulated)   ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ Finished runs               │ 4 of 4                   │ 4 of 4                   │
│ Excluded runs               │ 0                        │ 0                        │
│ Success rate                │ 100% (51%–100%), n=4     │ 50% (15%–85%), n=4       │
│ Regression rate             │ 0% (0%–49%), n=4         │ 0% (0%–49%), n=4         │
│ Mean tokens                 │ 1,043, n=4               │ 1,000, n=4               │
│ Cost per success (estimate) │ unknown                  │ unknown                  │
│ Outcomes                    │ passed 4                 │ passed 2, tests_failed 2 │
└─────────────────────────────┴──────────────────────────┴──────────────────────────┘
```

These models are simulated, and `mock-mixed` gets every second run wrong on purpose.
Note the wide ranges: four runs are not enough to tell 50% from 100%.

## Look closer

The first characters of an ID are enough.

```console
$ patchmark benchmark status c2a44138
Prevent duplicate event processing v1 — completed
8 completed
┏━━━━━━━━━━━━━━┳━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━┓
┃ Model        ┃ Run ┃ Status    ┃ Outcome      ┃ Attempts ┃ Detail        ┃
┡━━━━━━━━━━━━━━╇━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━┩
│ mock-mixed   │ 1   │ completed │ passed       │ 1        │ -             │
│ mock-mixed   │ 2   │ completed │ tests_failed │ 1        │ 1 of 4 failed │
│ mock-mixed   │ 3   │ completed │ passed       │ 1        │ -             │
│ mock-mixed   │ 4   │ completed │ tests_failed │ 1        │ 1 of 4 failed │
│ mock-success │ 1   │ completed │ passed       │ 1        │ -             │
│ mock-success │ 2   │ completed │ passed       │ 1        │ -             │
│ mock-success │ 3   │ completed │ passed       │ 1        │ -             │
│ mock-success │ 4   │ completed │ passed       │ 1        │ -             │
└──────────────┴─────┴───────────┴──────────────┴──────────┴───────────────┘
```

`completed` means that the tests ran to a verdict. The outcome says whether they passed.

## Share the results

```bash
patchmark page ID [ID ...] --output results.html
```

This writes one HTML file that works on its own. Give it several benchmarks to compare
models over several tasks. It shows every run with its patch, also the failed ones, and
labels simulated models.

## Use a real model

Copy `.env.example` to `.env`, add your key and restart the worker. Then add the model
and its current price, in USD per million tokens:

```bash
patchmark models add my-model --provider anthropic --model MODEL_ID
patchmark prices set MODEL_ID --provider anthropic --input PRICE --output PRICE
patchmark run --task pagination --model my-model --runs 1 --budget 1 --wait
```

A budget stops new requests before the estimated cost can exceed it. Without a price,
the cost is shown as unknown and no budget can be set.

## All commands

| Command | Purpose |
|---|---|
| `patchmark run` | Start a benchmark; repeat `--model` to compare |
| `patchmark benchmark list`, `status`, `cancel` | Follow and control benchmarks |
| `patchmark report ID --format markdown` | Compare models, ready to paste |
| `patchmark page ID ...` | Write a results page to share |
| `patchmark export ID --format json` | Every run with its patch, usage and results; also `csv` |
| `patchmark tasks list`, `import`, `verify` | Manage [benchmark tasks](benchmark-tasks.md) |
| `patchmark models list`, `add` | Manage model configurations |
| `patchmark prices list`, `set` | Manage the prices behind cost estimates |
| `patchmark doctor` | Check the environment |

Add `--help` to any command for its options.
