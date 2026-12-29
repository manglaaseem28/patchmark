"""Run execution against a real database: outcomes, retries, budgets, cancellation."""

from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from support import HIDDEN_TEST, SUCCESS, Harness, task_content

from patchmark.core.config import Settings
from patchmark.core.database import SessionFactory
from patchmark.core.errors import InvalidRequestError
from patchmark.models import Benchmark, BenchmarkRun, EvaluationResult, GeneratedArtifact
from patchmark.models.enums import AttemptStatus, BenchmarkStatus, Outcome, RunStatus
from patchmark.orchestration.recovery import reconcile
from patchmark.sandbox.base import SandboxInfrastructureError, SandboxResult, SandboxStatus
from patchmark.services import model_configs, tasks


@pytest.fixture
def harness(sessions: SessionFactory, settings: Settings) -> Harness:
    return Harness(sessions, settings)


def test_successful_benchmark(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success", runs=3)
    assert harness.benchmark(benchmark_id).status is BenchmarkStatus.PENDING
    harness.drain()

    benchmark = harness.benchmark(benchmark_id)
    assert benchmark.status is BenchmarkStatus.COMPLETED
    assert (benchmark.completed_run_count, benchmark.failed_run_count) == (3, 0)
    assert benchmark.finished_at
    for index, run in enumerate(harness.runs(benchmark_id), start=1):
        assert (run.run_index, run.status, run.outcome) == (index, "completed", "passed")
        [attempt] = harness.attempts(run.id)
        assert attempt.status is AttemptStatus.SUCCEEDED
        assert attempt.input_tokens
        assert attempt.input_cost_usd is None  # No price is configured.
        with harness.sessions() as session:
            result = session.scalars(select(EvaluationResult).filter_by(run_id=run.id)).one()
            kinds = set(session.scalars(select(GeneratedArtifact.kind).filter_by(run_id=run.id)))
        assert (result.patch_applied, result.tests_passed, result.regression_detected) == (
            True,
            1,
            False,
        )
        assert kinds == {"response", "patch", "sandbox_log"}


@pytest.mark.parametrize(
    ("model", "status", "outcome", "attempts"),
    [
        ("mock-incorrect", RunStatus.COMPLETED, Outcome.TESTS_FAILED, 1),
        ("mock-malformed", RunStatus.FAILED, Outcome.PATCH_MALFORMED, 1),
        ("mock-forbidden", RunStatus.FAILED, Outcome.PATCH_REJECTED, 1),
        ("mock-flaky", RunStatus.COMPLETED, Outcome.PASSED, 2),
        ("mock-rate-limit", RunStatus.FAILED, Outcome.PROVIDER_RATE_LIMIT, 3),
        ("mock-timeout", RunStatus.TIMED_OUT, Outcome.PROVIDER_TIMEOUT, 3),
        ("mock-error", RunStatus.FAILED, Outcome.PROVIDER_SERVER, 3),
    ],
)
def test_outcomes(
    harness: Harness, model: str, status: RunStatus, outcome: Outcome, attempts: int
) -> None:
    benchmark_id = harness.create(model)
    harness.drain()
    [run] = harness.runs(benchmark_id)
    assert (run.status, run.outcome, run.attempt_count) == (status, outcome, attempts)
    assert len(harness.attempts(run.id)) == attempts
    assert harness.benchmark(benchmark_id).status is BenchmarkStatus.COMPLETED


def test_missing_credentials_fail_without_retrying(harness: Harness) -> None:
    with harness.sessions.begin() as session:
        model_configs.create_model(
            session, name="claude", provider="anthropic", model="any", max_output_tokens=100
        )
    benchmark_id = harness.create("claude")
    harness.drain()
    [run] = harness.runs(benchmark_id)
    assert (run.outcome, run.attempt_count) == (Outcome.PROVIDER_AUTH, 1)


def test_sandbox_failures_retry_without_calling_the_model_again(harness: Harness) -> None:
    def fail_twice(call: int) -> None:
        if call <= 2:
            raise SandboxInfrastructureError("docker is down")

    harness.sandbox.before = fail_twice
    benchmark_id = harness.create("mock-success")
    harness.drain()
    [run] = harness.runs(benchmark_id)
    assert (run.outcome, run.attempt_count, run.sandbox_failure_count) == (Outcome.PASSED, 1, 2)


def test_sandbox_failures_are_bounded(harness: Harness) -> None:
    def always_fail(call: int) -> None:
        raise SandboxInfrastructureError("docker is down")

    harness.sandbox.before = always_fail
    benchmark_id = harness.create("mock-success")
    harness.drain()
    [run] = harness.runs(benchmark_id)
    assert run.outcome is Outcome.SANDBOX_INFRASTRUCTURE
    assert len(harness.sandbox.calls) == harness.settings.max_sandbox_attempts


def test_unexpected_errors_end_the_run(harness: Harness) -> None:
    def explode(call: int) -> None:
        raise RuntimeError("bug")

    harness.sandbox.before = explode
    benchmark_id = harness.create("mock-success")
    harness.drain()
    assert harness.runs(benchmark_id)[0].outcome is Outcome.INTERNAL_ERROR


def test_cancelling_before_and_during_execution(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success", runs=3)

    def cancel_mid_run(call: int) -> SandboxResult:
        with harness.sessions.begin() as session:
            benchmark = harness.store.cancel(session, benchmark_id)
            assert benchmark.status is BenchmarkStatus.CANCELLING  # One run is still active.
        return SandboxResult(SandboxStatus.CANCELLED, 1, "fake", "fake", [])

    harness.sandbox.before = cancel_mid_run
    harness.drain()
    benchmark = harness.benchmark(benchmark_id)
    assert benchmark.status is BenchmarkStatus.CANCELLED
    runs = harness.runs(benchmark_id)
    assert {run.outcome for run in runs} == {Outcome.CANCELLED}
    assert len(harness.sandbox.calls) == 1
    # What the active run already spent stays on record.
    assert [len(harness.attempts(run.id)) for run in runs] == [1, 0, 0]
    with harness.sessions.begin() as session:  # Cancelling again is harmless.
        assert harness.store.cancel(session, benchmark_id).status is BenchmarkStatus.CANCELLED


def test_queue_outage_delays_but_does_not_lose_runs(harness: Harness) -> None:
    harness.queue_down = True
    benchmark_id = harness.create("mock-success", runs=2)
    assert harness.queue == []
    harness.queue_down = False
    assert reconcile(harness.store, harness.dispatcher) == (0, 2)
    assert reconcile(harness.store, harness.dispatcher) == (0, 0)  # Just published.
    harness.drain()
    assert harness.benchmark(benchmark_id).status is BenchmarkStatus.COMPLETED


def test_budget_stops_further_requests(harness: Harness) -> None:
    with harness.sessions.begin() as session:
        model_configs.add_price(
            session,
            provider="mock",
            model="mock-success",
            input_per_million=Decimal(0),
            output_per_million=Decimal(1_000),
        )
    # One request reserves up to 100 tokens x $0.001 = $0.10, then settles far lower.
    benchmark_id = harness.create(
        "mock-success", runs=4, max_output_tokens=100, budget_usd=Decimal("0.14")
    )
    harness.drain()
    outcomes = [run.outcome for run in harness.runs(benchmark_id)]
    assert outcomes[0] is Outcome.PASSED
    assert outcomes[-1] is Outcome.BUDGET_EXCEEDED
    spent = sum(
        attempt.output_cost_usd or 0
        for run in harness.runs(benchmark_id)
        for attempt in harness.attempts(run.id)
    )
    assert 0 < spent <= Decimal("0.14")


def test_budget_requires_known_prices(harness: Harness) -> None:
    with pytest.raises(InvalidRequestError, match="needs a price"):
        harness.create("mock-success", budget_usd=Decimal(1))


def test_idempotency_key_returns_the_same_benchmark(harness: Harness) -> None:
    first = harness.create("mock-success", idempotency_key="k")
    assert harness.create("mock-success", idempotency_key="k") == first


def test_prompt_does_not_leak_tests_or_solutions(harness: Harness) -> None:
    prompt = harness.benchmark(harness.create("mock-success")).user_prompt
    assert "x = 1" in prompt
    assert "test_hidden_marker" in HIDDEN_TEST
    assert "test_hidden_marker" not in prompt
    assert SUCCESS not in prompt


def test_database_rejects_duplicate_runs_and_version_edits(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success")
    [run] = harness.runs(benchmark_id)
    with pytest.raises(IntegrityError), harness.sessions.begin() as session:
        session.add(
            BenchmarkRun(
                benchmark_id=benchmark_id,
                model_configuration_id=run.model_configuration_id,
                model_snapshot={},
                run_index=run.run_index,
            )
        )
    with pytest.raises(IntegrityError, match="immutable"), harness.sessions.begin() as session:
        session.execute(text("UPDATE benchmark_task_versions SET problem_statement = 'easier'"))


def test_new_versions_leave_old_ones_alone(harness: Harness) -> None:
    with harness.sessions.begin() as session:
        tasks.add_version(session, "set-x", task_content(problem_statement="Changed"))
    with harness.sessions() as session:
        assert tasks.get_version(session, "set-x").version == 2
        assert tasks.get_version(session, "set-x", 1).problem_statement == "x should be 2"


def test_cancelling_does_not_reopen_a_benchmark_that_just_finished(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success")
    with harness.sessions.begin() as session:
        stale = session.get_one(Benchmark, benchmark_id)
        assert stale.status is BenchmarkStatus.PENDING
        harness.drain()  # Finishes in other sessions, after this one read the row.
        harness.store.cancel(session, benchmark_id)
    assert harness.benchmark(benchmark_id).status is BenchmarkStatus.COMPLETED
