"""The real pipeline: a Celery worker process, Redis, PostgreSQL and Docker."""

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import redis
from celery import Celery
from sqlalchemy import select
from support import Harness

from patchmark.core.config import Settings
from patchmark.core.database import SessionFactory
from patchmark.models import ComponentStatus, EvaluationResult
from patchmark.models.enums import BenchmarkStatus, Outcome
from patchmark.orchestration.dispatch import Dispatcher
from patchmark.workers.celery_app import EXECUTE_RUN

pytestmark = [pytest.mark.e2e, pytest.mark.docker]


@pytest.fixture
def broker_url() -> str:
    # A separate Redis database, so a developer's own worker never sees these tasks.
    url = Settings(_env_file=None).redis_url.rsplit("/", 1)[0] + "/15"
    redis.Redis.from_url(url).flushdb()
    return url


@pytest.fixture
def harness(sessions: SessionFactory, settings: Settings) -> Harness:
    return Harness(sessions, settings)


@pytest.fixture
def worker(
    harness: Harness, database_url: str, broker_url: str, tmp_path: Path
) -> Iterator[subprocess.Popen[bytes]]:
    command = [sys.executable, "-m", "celery", "-A", "patchmark.workers.celery_app", "worker"]
    command += ["--beat", "--concurrency=2", f"--schedule={tmp_path / 'beat'}"]
    environment = {
        **os.environ,
        "PATCHMARK_DATABASE_URL": database_url,
        "PATCHMARK_REDIS_URL": broker_url,
    }
    log_path = tmp_path / "worker.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(command, env=environment, stdout=log, stderr=log)
        yield process
        process.terminate()
        process.wait(timeout=20)
    print(log_path.read_text())  # Shown by pytest when a test fails.


def test_benchmark_runs_end_to_end(
    harness: Harness, worker: subprocess.Popen[bytes], broker_url: str
) -> None:
    celery = Celery(broker=broker_url)
    harness.dispatcher = Dispatcher(
        harness.sessions, lambda run_id, _: celery.send_task(EXECUTE_RUN, args=[str(run_id)])
    )
    benchmark_id = harness.create("mock-success", "mock-incorrect", "mock-flaky", runs=2)

    deadline = time.monotonic() + 60
    while harness.benchmark(benchmark_id).status is not BenchmarkStatus.COMPLETED:
        assert worker.poll() is None, "the worker exited"
        assert time.monotonic() < deadline, "the benchmark did not finish"
        time.sleep(0.25)

    outcomes = {(r.model_snapshot["model"], r.outcome) for r in harness.runs(benchmark_id)}
    assert outcomes == {
        ("mock-success", Outcome.PASSED),
        ("mock-incorrect", Outcome.TESTS_FAILED),
        ("mock-flaky", Outcome.PASSED),
    }
    with harness.sessions() as session:
        for result in session.scalars(select(EvaluationResult)):
            assert result.sandbox_image_id.startswith("sha256:")
            assert result.regression_detected is False
        status = session.get_one(ComponentStatus, "worker").details
    assert status["docker_available"]
    assert status["images"] == {"python-3.13": True}
