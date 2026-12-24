"""Duplicate delivery, competing workers and workers that die mid-run."""

import threading
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from support import Harness

from patchmark.core.config import Settings
from patchmark.core.database import SessionFactory
from patchmark.models.base import utcnow
from patchmark.models.enums import AttemptStatus, BenchmarkStatus, Outcome, RunStatus
from patchmark.orchestration.recovery import reconcile
from patchmark.orchestration.store import RunStore
from patchmark.providers.mock import MockProvider


class WorkerKilled(BaseException):
    """Like SIGKILL: no `except Exception` handler gets to clean up."""


@pytest.fixture
def harness(sessions: SessionFactory, settings: Settings) -> Harness:
    return Harness(sessions, settings)


def later(harness: Harness) -> RunStore:
    """A store whose clock is past every lease."""
    return RunStore(harness.sessions, harness.settings, now=lambda: utcnow() + timedelta(hours=1))


def kill_on_first_call(call: int) -> None:
    if call == 1:
        raise WorkerKilled


def test_duplicate_delivery_after_completion_does_nothing(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success")
    message = harness.queue[0]
    harness.queue += [message, message]
    harness.drain()
    [run] = harness.runs(benchmark_id)
    assert (run.outcome, run.claim_count) == (Outcome.PASSED, 1)
    assert len(harness.sandbox.calls) == 1


def test_concurrent_deliveries_run_once(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success")
    [(run_id, _)] = harness.queue
    barrier = threading.Barrier(5)

    def work() -> None:
        barrier.wait()
        harness.executor().execute(run_id)

    threads = [threading.Thread(target=work) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    [run] = harness.runs(benchmark_id)
    assert (run.outcome, run.claim_count, run.attempt_count) == (Outcome.PASSED, 1, 1)
    assert len(harness.sandbox.calls) == 1


def test_concurrent_runs_keep_progress_consistent(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success", "mock-malformed", runs=6)
    run_ids = [run_id for run_id, _ in harness.queue]
    threads = [
        threading.Thread(target=harness.executor().execute, args=(run_id,)) for run_id in run_ids
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    benchmark = harness.benchmark(benchmark_id)
    assert benchmark.status is BenchmarkStatus.COMPLETED
    assert (benchmark.completed_run_count, benchmark.failed_run_count) == (6, 6)


def test_worker_death_during_evaluation_reuses_the_response(harness: Harness) -> None:
    harness.sandbox.before = kill_on_first_call
    benchmark_id = harness.create("mock-success")
    with pytest.raises(WorkerKilled):
        harness.drain()
    [run] = harness.runs(benchmark_id)
    assert run.status is RunStatus.EVALUATING

    assert reconcile(harness.store, harness.dispatcher) == (0, 0)  # The lease still holds.
    assert reconcile(later(harness), harness.dispatcher) == (1, 1)
    harness.drain()
    [run] = harness.runs(benchmark_id)
    assert (run.outcome, run.attempt_count, run.claim_count) == (Outcome.PASSED, 1, 2)


def test_worker_death_during_generation_records_an_abandoned_attempt(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    generate: Callable[..., Any] = MockProvider.generate
    calls = []

    def die_once(self: MockProvider, request: Any) -> Any:
        calls.append(request)
        if len(calls) == 1:
            raise WorkerKilled
        return generate(self, request)

    monkeypatch.setattr(MockProvider, "generate", die_once)
    benchmark_id = harness.create("mock-success")
    with pytest.raises(WorkerKilled):
        harness.drain()
    reconcile(later(harness), harness.dispatcher)
    harness.drain()
    [run] = harness.runs(benchmark_id)
    assert run.outcome is Outcome.PASSED
    statuses = [attempt.status for attempt in harness.attempts(run.id)]
    assert statuses == [AttemptStatus.ABANDONED, AttemptStatus.SUCCEEDED]


def test_a_stalled_worker_cannot_overwrite_its_replacement(harness: Harness) -> None:
    def stall(call: int) -> None:
        if call == 1:  # While this worker stalls, its lease expires and another finishes.
            reconcile(later(harness), harness.dispatcher)
            harness.executor().execute(harness.queue.pop()[0])

    harness.sandbox.before = stall
    benchmark_id = harness.create("mock-success")
    harness.executor().execute(harness.queue.pop()[0])
    [run] = harness.runs(benchmark_id)
    assert (run.outcome, run.claim_count) == (Outcome.PASSED, 2)
    assert harness.benchmark(benchmark_id).completed_run_count == 1


def test_runs_that_keep_killing_workers_are_given_up(harness: Harness) -> None:
    def always_kill(call: int) -> None:
        raise WorkerKilled

    harness.sandbox.before = always_kill
    benchmark_id = harness.create("mock-success")
    for _ in range(harness.settings.max_claims):
        with pytest.raises(WorkerKilled):
            harness.drain()
        reconcile(later(harness), harness.dispatcher)
    [run] = harness.runs(benchmark_id)
    assert (run.status, run.outcome) == (RunStatus.FAILED, Outcome.WORKER_LOST)
    assert harness.benchmark(benchmark_id).status is BenchmarkStatus.COMPLETED


def test_lost_worker_of_a_cancelled_benchmark(harness: Harness) -> None:
    harness.sandbox.before = kill_on_first_call
    benchmark_id = harness.create("mock-success")
    with pytest.raises(WorkerKilled):
        harness.drain()
    with harness.sessions.begin() as session:
        harness.store.cancel(session, benchmark_id)
    reconcile(later(harness), harness.dispatcher)
    assert harness.benchmark(benchmark_id).status is BenchmarkStatus.CANCELLED
