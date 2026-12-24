from decimal import Decimal
from typing import Any

import pytest

from patchmark.analytics.metrics import RunRecord, compute_metrics
from patchmark.analytics.statistics import mean, percentile, sample_stdev, wilson_interval
from patchmark.models.enums import Outcome


def record(outcome: Outcome = Outcome.PASSED, **overrides: Any) -> RunRecord:
    defaults: dict[str, Any] = {
        "attempt_count": 1,
        "latency_ms": 100,
        "total_tokens": 10,
        "cost_usd": Decimal("0.01"),
        "regression_detected": False,
    }
    return RunRecord(outcome=outcome, **{**defaults, **overrides})


def test_wilson_interval_matches_published_values() -> None:
    # Reference: Newcombe (1998), 95% score intervals without continuity correction.
    assert wilson_interval(81, 263) == pytest.approx((0.2553, 0.3662), abs=1e-4)
    assert wilson_interval(15, 148) == pytest.approx((0.0624, 0.1605), abs=1e-4)
    assert wilson_interval(0, 20) == pytest.approx((0.0, 0.1611), abs=1e-4)
    assert wilson_interval(0, 0) is None


def test_small_samples_never_look_certain() -> None:
    interval = wilson_interval(3, 3)
    assert interval
    assert interval[0] < 0.5
    assert interval[1] == pytest.approx(1.0)


def test_percentile_and_deviation() -> None:
    assert percentile([4, 1, 3, 2], 0.5) == 2.5
    assert percentile(list(range(1, 101)), 0.95) == pytest.approx(95.05)
    assert percentile([7], 0.95) == 7
    assert sample_stdev([2, 4, 4, 4, 5, 5, 7, 9]) == pytest.approx(2.13809, abs=1e-5)
    assert (percentile([], 0.5), mean([]), sample_stdev([1])) == (None, None, None)


def test_success_rate_excludes_runs_that_say_nothing_about_the_model() -> None:
    metrics = compute_metrics(
        [
            record(),
            record(Outcome.TESTS_FAILED),
            record(Outcome.PATCH_MALFORMED),
            record(Outcome.EVALUATION_TIMEOUT),
            record(Outcome.CANCELLED),
            record(Outcome.PROVIDER_AUTH),
            record(Outcome.SANDBOX_INFRASTRUCTURE),
        ]
    )
    assert (metrics["success_rate"].value, metrics["success_rate"].sample_size) == (0.25, 4)
    assert metrics["patch_failure_rate"].value == 0.25
    assert metrics["timeout_rate"].value == 0.25


def test_success_after_a_retry_is_reported_separately() -> None:
    metrics = compute_metrics([record(), record(attempt_count=2)])
    assert metrics["success_rate"].value == 1
    assert metrics["first_attempt_success_rate"].value == 0.5
    assert metrics["solutions_found"].value == 2


def test_cost_per_success_includes_failures_and_needs_every_cost() -> None:
    failed = record(Outcome.TESTS_FAILED, cost_usd=Decimal("0.03"))
    assert compute_metrics([record(), failed])["cost_per_success"].value == pytest.approx(0.04)
    unknown = record(cost_usd=None)
    metrics = compute_metrics([record(), unknown])
    assert metrics["cost_per_success"].value is None
    assert (metrics["cost_mean"].value, metrics["cost_mean"].sample_size) == (0.01, 1)
    assert compute_metrics([failed])["cost_per_success"].value is None


def test_regression_rate_only_counts_measured_runs() -> None:
    runs = [
        record(Outcome.REGRESSION, regression_detected=True),
        record(),
        record(regression_detected=None),
    ]
    metric = compute_metrics(runs)["regression_rate"]
    assert (metric.value, metric.sample_size) == (0.5, 2)


def test_no_runs() -> None:
    metrics = compute_metrics([])
    assert all(m.value in (None, 0) and m.sample_size == 0 for m in metrics.values())
