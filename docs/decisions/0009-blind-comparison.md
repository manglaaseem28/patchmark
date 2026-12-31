# 0009 — People compare solutions without knowing the models

**Status:** accepted

## Context
Tests say whether code works. They do not say whether anyone would want to maintain it,
and they cannot separate two solutions that both pass. A person can, but someone who knows
that a famous model wrote a solution tends to rate it higher.

## Decision
**What stays hidden.** Until a judgement is saved, the API returns only the task, both
patches and their test results. It leaves out the models, the runs, the benchmark, and
anything that hints at a model: time, tokens, cost and the model's own explanation. The
dashboard cannot reveal by accident what it never received. The side of each solution is
random.

**Which pairs are fair.**
- Both solutions come from one benchmark, so they answered the same prompt.
- Real and simulated models are never paired.
- Identical patches are not shown: there is nothing to choose.
- A solution meets each other model at most once. Judging one lucky solution many times
  would look like more evidence than it is.
- Pairs in which both solutions passed come first, then the models compared least so far.

**What a judgement is.** One per comparison, and final, because the models are known
afterwards. "Both are equally good" and "neither is acceptable" are answers of their own.
They are counted, but are not part of the win rate.

**How it is reported.** Preferences have their own page and never change a success rate.
Their chart has no colour, because blue means passed tests.

## Consequences
- Leaving out identical patches hides that two models agree. The number of judgements can
  therefore be much smaller than the number of runs.
- A win rate depends on the opponents. The table of model against model shows them.
- This prevents bias, not cheating. The same person can open the benchmark in another tab,
  and a comment in a patch can give its author away.
- There are no accounts, so the judgements of several people cannot be told apart.
