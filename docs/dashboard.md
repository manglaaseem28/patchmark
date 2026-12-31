# Dashboard

The dashboard starts benchmarks and shows their results. It runs on your own machine:

```bash
make start
```

Open <http://127.0.0.1:8000>. `make start` runs the API, the dashboard and the worker
together, and `Ctrl-C` stops them.

## Start a benchmark

![The form for a new benchmark, with the highest possible cost next to it](images/new-benchmark.webp)

1. Choose a **task** and one or more **models**. Simulated models are free and need no
   API key.
2. Set the **runs per model**. The form says how much that many runs can prove. Five
   successes out of five only show that the real rate is above about 57%.
3. Check the **highest possible cost**. It assumes that every answer uses the whole
   output limit, so the real cost is usually much lower. Set a **budget** for a hard
   limit.

The page fills in while the runs finish. You can close it: the worker goes on.

## Read a result

![A benchmark: success rates with their ranges, and one square for every run](images/benchmark.webp)

- **The dot** is the share of runs that passed. **The line** is the 95% range. If two
  lines overlap, these runs do not show which model is better.
- **Each square** is one run: blue passed, red failed, grey is not counted because the
  cause was an outage, the budget or a cancellation. Select one to open it.
- **All measurements** lists latency, tokens and cost. Point at a name to read its
  definition.

## Look at one run

![One failed run with its patch and the number of tests it passed](images/run.webp)

The top says what happened in plain words. Below it are the patch, every hidden test
with the reason it failed, the model's full answer, the test output, and the settings
that reproduce the run.

## Compare two solutions blind

![Two solutions to the same task side by side, called A and B, without the models' names](images/blind-comparison.webp)

Two solutions can both pass and still differ: one is clear, the other hard to maintain.
Only a person can judge that, and names get in the way.

1. Select **Blind comparison → Compare two solutions**, or **Compare blind** on a finished
   benchmark to use only its solutions.
2. Read both patches and their tests. You see no model, time or cost.
3. Choose **A**, **B**, **both are equally good** or **neither is acceptable**. Reasons and
   a comment are optional.
4. Save. Now you see who wrote what, and what it cost. A judgement is final.

**Skip this pair** if you cannot decide; it comes back later. The **Blind comparison** page
shows how often each model was preferred, model against model, and why. **Both passed**
counts only pairs that the tests cannot decide.

You need a finished benchmark with at least two models that gave different patches.
[How pairs are chosen](decisions/0009-blind-comparison.md) explains the rules.

## Share the results

**Download → Results page to share** writes one HTML file that works without Patchmark.
It includes the failed runs and labels simulated models. To compare models over several
tasks in one file, use [`patchmark page`](command-line.md#share-the-results).

![A results page for five tasks and three models](images/results-page.png)

## Add a real model

1. Put the provider's key in `.env` and restart `make start`. **System** shows whether
   the worker found it. The key itself is never sent to the browser.
2. **Models → Add a model:** enter the model ID from the provider's documentation.
3. **Models → Set a price:** enter the current price. Without one, costs stay unknown
   and no budget can be set.

Start with one run and a small budget.

## If something is wrong

A warning at the top of every page appears when the worker or the queue is not running.
**System** shows each part with the command that fixes it.

| What you see | What to do |
|---|---|
| The browser cannot connect | Run `make start` and leave it running |
| The API documentation opens instead of the dashboard | Run `make dashboard`, then restart |
| A benchmark stays pending | Check the worker on the **System** page |
| Every run of a real model failed the same way | Open a run: it names the cause, such as a refused key |
