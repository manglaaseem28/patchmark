"""Aggregate metrics over a group of runs.

To add a metric, write a function from runs to a MetricValue and register it with
`@metric(...)`. Reports, exports and the API pick it up. The definitions here are
the reference for docs/evaluation-methodology.md.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from patchmark.analytics.statistics import mean, percentile, sample_stdev, wilson_interval
from patchmark.models.enums import Outcome
from patchmark.orchestration.state_machine import MODEL_ATTRIBUTABLE

Unit = Literal["ratio", "count", "ms", "tokens", "usd"]

PATCH_FAILURES = frozenset(
    {
        Outcome.PATCH_MISSING,
        Outcome.PATCH_MALFORMED,
        Outcome.PATCH_REJECTED,
        Outcome.PATCH_APPLY_FAILED,
    }
)


@dataclass(frozen=True)
class RunRecord:
    """What the metrics need to know about one finished run."""

    outcome: Outcome
    attempt_count: int
    # Of the attempt that produced the answer. None if no attempt did.
    latency_ms: int | None
    # Over all attempts. None if any attempt may have used an unreported amount.
    total_tokens: int | None
    cost_usd: Decimal | None
    regression_detected: bool | None

    @property
    def attributable(self) -> bool:
        return self.outcome in MODEL_ATTRIBUTABLE

    @property
    def passed(self) -> bool:
        return self.outcome is Outcome.PASSED


class MetricValue(BaseModel):
    value: float | None
    # How many runs the value is based on. Always shown next to it.
    sample_size: int
    low: float | None = None
    high: float | None = None


class MetricDefinition(BaseModel):
    name: str
    label: str
    unit: Unit
    # Estimated values depend on user-entered prices.
    estimated: bool
    description: str


MetricFunction = Callable[[Sequence[RunRecord]], MetricValue]
_REGISTRY: dict[str, tuple[MetricDefinition, MetricFunction]] = {}


def metric(
    name: str, label: str, unit: Unit, description: str, *, estimated: bool = False
) -> Callable[[MetricFunction], MetricFunction]:
    def register(function: MetricFunction) -> MetricFunction:
        if name in _REGISTRY:
            raise ValueError(f"metric {name!r} is already registered")
        definition = MetricDefinition(
            name=name, label=label, unit=unit, estimated=estimated, description=description
        )
        _REGISTRY[name] = (definition, function)
        return function

    return register


def metric_definitions() -> list[MetricDefinition]:
    return [definition for definition, _ in _REGISTRY.values()]


def compute_metrics(runs: Sequence[RunRecord]) -> dict[str, MetricValue]:
    return {name: function(runs) for name, (_, function) in _REGISTRY.items()}


def proportion(matching: int, total: int) -> MetricValue:
    """A share with its 95% range."""
    interval = wilson_interval(matching, total)
    return MetricValue(
        value=matching / total if total else None,
        sample_size=total,
        low=interval[0] if interval else None,
        high=interval[1] if interval else None,
    )


def _judged(runs: Sequence[RunRecord]) -> list[RunRecord]:
    return [run for run in runs if run.attributable]


def _latencies(runs: Sequence[RunRecord]) -> list[int]:
    return [run.latency_ms for run in runs if run.latency_ms is not None]


def _tokens(runs: Sequence[RunRecord]) -> list[int]:
    return [run.total_tokens for run in runs if run.total_tokens is not None]


def _costs(runs: Sequence[RunRecord]) -> list[Decimal]:
    return [run.cost_usd for run in runs if run.cost_usd is not None]


@metric(
    "success_rate",
    "Success rate",
    "ratio",
    "Runs that passed all tests, out of the runs that say something about the model. "
    "Cancelled runs and provider or infrastructure failures are left out.",
)
def success_rate(runs: Sequence[RunRecord]) -> MetricValue:
    judged = _judged(runs)
    return proportion(sum(run.passed for run in judged), len(judged))


@metric(
    "first_attempt_success_rate",
    "First-attempt success",
    "ratio",
    "Like the success rate, but a run counts as a success only if its first provider "
    "request was answered. Shows how much provider retries contributed.",
)
def first_attempt_success_rate(runs: Sequence[RunRecord]) -> MetricValue:
    judged = _judged(runs)
    return proportion(sum(run.passed and run.attempt_count == 1 for run in judged), len(judged))


@metric(
    "solutions_found",
    "Solutions found",
    "count",
    "Independent runs that passed. At least one means the model can solve the task, "
    "though perhaps not reliably.",
)
def solutions_found(runs: Sequence[RunRecord]) -> MetricValue:
    judged = _judged(runs)
    return MetricValue(value=sum(run.passed for run in judged), sample_size=len(judged))


@metric(
    "regression_rate",
    "Regression rate",
    "ratio",
    "Runs that broke existing behaviour, out of the runs whose regression tests ran.",
)
def regression_rate(runs: Sequence[RunRecord]) -> MetricValue:
    measured = [run for run in runs if run.regression_detected is not None]
    return proportion(sum(bool(run.regression_detected) for run in measured), len(measured))


@metric(
    "patch_failure_rate",
    "Unusable patches",
    "ratio",
    "Judged runs whose patch was missing, malformed, not allowed or did not apply.",
)
def patch_failure_rate(runs: Sequence[RunRecord]) -> MetricValue:
    judged = _judged(runs)
    return proportion(sum(run.outcome in PATCH_FAILURES for run in judged), len(judged))


@metric("timeout_rate", "Test timeouts", "ratio", "Judged runs whose tests did not finish in time.")
def timeout_rate(runs: Sequence[RunRecord]) -> MetricValue:
    judged = _judged(runs)
    timeouts = sum(run.outcome is Outcome.EVALUATION_TIMEOUT for run in judged)
    return proportion(timeouts, len(judged))


@metric("latency_mean", "Mean latency", "ms", "Time to a complete answer, without retries.")
def latency_mean(runs: Sequence[RunRecord]) -> MetricValue:
    values = _latencies(runs)
    return MetricValue(value=mean(values), sample_size=len(values))


@metric("latency_median", "Median latency", "ms", "Half of all answers were at least this fast.")
def latency_median(runs: Sequence[RunRecord]) -> MetricValue:
    values = _latencies(runs)
    return MetricValue(value=percentile(values, 0.5), sample_size=len(values))


@metric(
    "latency_p95",
    "P95 latency",
    "ms",
    "95% of answers were at least this fast. With fewer than 20 runs this is close to the maximum.",
)
def latency_p95(runs: Sequence[RunRecord]) -> MetricValue:
    values = _latencies(runs)
    return MetricValue(value=percentile(values, 0.95), sample_size=len(values))


@metric("latency_stdev", "Latency deviation", "ms", "Sample standard deviation between runs.")
def latency_stdev(runs: Sequence[RunRecord]) -> MetricValue:
    values = _latencies(runs)
    return MetricValue(value=sample_stdev(values), sample_size=len(values))


@metric(
    "tokens_mean",
    "Mean tokens",
    "tokens",
    "Reported input and output tokens per run, including retries. Runs with unreported usage "
    "are left out.",
)
def tokens_mean(runs: Sequence[RunRecord]) -> MetricValue:
    values = _tokens(runs)
    return MetricValue(value=mean(values), sample_size=len(values))


@metric("tokens_total", "Total tokens", "tokens", "Sum over runs with reported usage.")
def tokens_total(runs: Sequence[RunRecord]) -> MetricValue:
    values = _tokens(runs)
    return MetricValue(value=sum(values) if values else None, sample_size=len(values))


@metric(
    "cost_mean",
    "Cost per run",
    "usd",
    "Reported tokens times your configured prices, including retries.",
    estimated=True,
)
def cost_mean(runs: Sequence[RunRecord]) -> MetricValue:
    values = [float(cost) for cost in _costs(runs)]
    return MetricValue(value=mean(values), sample_size=len(values))


@metric(
    "cost_per_success",
    "Cost per success",
    "usd",
    "Cost of all runs, failed ones included, divided by successes. Unknown if any run's cost is.",
    estimated=True,
)
def cost_per_success(runs: Sequence[RunRecord]) -> MetricValue:
    costs, successes = _costs(runs), sum(run.passed for run in runs)
    known = bool(runs) and len(costs) == len(runs) and successes > 0
    value = float(sum(costs)) / successes if known else None
    return MetricValue(value=value, sample_size=len(costs))
