# Evaluation methodology

## What a run measures

Each run sends the same frozen prompt to a model once, validates the returned
patch, applies it in a fresh container and runs two test suites the model never
sees:

- **Target tests** check the requested change. They fail on the unchanged code.
- **Regression tests** check behaviour that already worked. They pass on the
  unchanged code. Tasks without them are reported as "not covered", never as
  "no regressions".

A run passes only if both suites exit cleanly, nothing fails and at least one
target test passes. Collecting zero tests is a failure.

## Outcomes and the success rate

The success rate only counts outcomes that say something about the model
([ADR 0007](decisions/0007-outcome-attribution.md)).

| Counted | Left out |
|---|---|
| Passed, tests failed, regression, no test results | Cancelled |
| Patch missing, malformed, not allowed, does not apply | Provider errors, rate limits and timeouts |
| Tests timed out, memory limit exceeded | Sandbox failures, budget stops, lost workers, internal errors |

Reports always show how many runs were left out.

## Metrics

Every value is shown with its sample size, `n`. The definitions live in
`backend/patchmark/analytics/metrics.py`.

| Metric | Definition | `n` |
|---|---|---|
| Success rate | Passed ÷ counted runs | Counted runs |
| First-attempt success | Passed without a provider retry ÷ counted runs | Counted runs |
| Solutions found | Independent runs that passed | Counted runs |
| Regression rate | Runs that broke existing behaviour ÷ runs whose regression tests ran | Runs with regression results |
| Unusable patches | Missing, malformed, not allowed or unappliable ÷ counted runs | Counted runs |
| Test timeouts | Evaluation timeouts ÷ counted runs | Counted runs |
| Latency | Time to the answer that was used; retries are not included | Answered runs |
| Tokens | Reported input + output over all attempts of a run | Runs with known usage |
| Cost per run | Tokens × your configured prices, including retries | Runs with known cost |
| Cost per success | Cost of all runs, failures included ÷ passed runs | Runs with known cost |

- Rates have 95% Wilson confidence intervals, which stay realistic for small
  samples: three passes out of three gives 44%–100%.
- P95 uses linear interpolation. Below about 20 runs it is close to the maximum.
- Cost is **unknown**, not zero, when a price is missing or a request that may have
  been billed did not report its usage.

## What people prefer

A [blind comparison](dashboard.md#compare-two-solutions-blind) is an opinion about the code,
not a measurement of whether it works. It is reported separately and never changes a
success rate.

| Number | Definition | `n` |
|---|---|---|
| Win rate | Pairs a model won ÷ pairs it won or lost | Pairs with a winner |
| Equally good, neither acceptable | Counted, but not part of the win rate | All judged pairs |

- Win rates have the same 95% intervals as success rates.
- A solution meets each other model at most once, and identical patches are left out
  ([ADR 0009](decisions/0009-blind-comparison.md)).
- A win rate depends on the opponents, so look at model against model as well.
- Test results are visible while judging. Use **Both passed** to see preferences that the
  tests cannot explain.

## Limitations

- Passing tests is evidence, not proof, of a correct solution. Quality,
  maintainability and security are not measured automatically. Blind comparisons add one
  person's view of them.
- Five small Python tasks do not represent software engineering in general.
- The built-in tasks are public, so future models may have seen them.
- Models answer once, without tools or feedback. This does not measure agents.
- Wrong line counts in `@@` headers are repaired, and the evaluation records it.
- Tests and generated code share a process, so hostile code could fake a pass
  ([ADR 0006](decisions/0006-sandbox-without-mounts.md)).
- Overlapping confidence intervals mean the data does not show which model is better.
