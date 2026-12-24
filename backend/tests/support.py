"""Test doubles and helpers shared by integration tests."""

import time
from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy import select

from patchmark.core.config import ProviderSecrets, Settings
from patchmark.core.database import SessionFactory
from patchmark.models import Benchmark, BenchmarkRun, ModelAttempt
from patchmark.models.enums import Category, Difficulty
from patchmark.orchestration.dispatch import Dispatcher
from patchmark.orchestration.executor import RunExecutor
from patchmark.orchestration.store import RunStore
from patchmark.providers.registry import ProviderRegistry
from patchmark.sandbox.base import SandboxRequest, SandboxResult, SandboxStatus, SuiteResult
from patchmark.schemas.manifest import TaskMetadata, TaskVersionContent
from patchmark.services import benchmarks, model_configs, tasks

SUCCESS = "--- a/src/app.py\n+++ b/src/app.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
INCORRECT = SUCCESS.replace("+x = 2", "+x = 3")
HIDDEN_TEST = "from app import x\ndef test_hidden_marker(): assert x == 2\n"


def task_content(**overrides: Any) -> TaskVersionContent:
    data: dict[str, Any] = {
        "allowed_paths": ["src"],
        "evaluation": {
            "command": ["pytest", "tests/target"],
            "regression_command": ["pytest", "tests/regression"],
        },
        "problem_statement": "x should be 2",
        "expected_behavior": "x equals 2",
        "source_files": {"src/app.py": "x = 1\n"},
        "evaluation_files": {
            "tests/target/test_app.py": HIDDEN_TEST,
            "tests/regression/test_old.py": "import app\ndef test_old(): assert app.x\n",
        },
        "mock_patches": {"success": SUCCESS, "incorrect": INCORRECT},
    }
    return TaskVersionContent(**{**data, **overrides})


def task_metadata() -> TaskMetadata:
    return TaskMetadata(
        name="Set x",
        description="A tiny task",
        difficulty=Difficulty.EASY,
        category=Category.BUG_FIXING,
    )


class FakeSandbox:
    """Judges patches by content. `before` can fail or interfere with a call."""

    def __init__(self) -> None:
        self.calls: list[SandboxRequest] = []
        self.before: Callable[[int], SandboxResult | None] = lambda call: None

    def run(self, request: SandboxRequest, should_cancel: Callable[[], bool]) -> SandboxResult:
        self.calls.append(request)
        if (override := self.before(len(self.calls))) is not None:
            return override
        solved = "+x = 2" in (request.patch or "")
        return SandboxResult(
            status=SandboxStatus.FINISHED,
            duration_ms=5,
            image="fake",
            image_id="sha256:fake",
            suites=[suite("target", solved), suite("regression", True)],
        )


def suite(name: Any, ok: bool) -> SuiteResult:
    return SuiteResult(
        name=name,
        exit_code=0 if ok else 1,
        timed_out=False,
        duration_ms=1,
        output=f"{name} output",
        output_truncated=False,
        tests=[{"name": "t", "outcome": "passed" if ok else "failed", "duration_ms": 1}],  # type: ignore[list-item]
    )


class Harness:
    """The orchestrator wired to a real database, a fake queue and a fake sandbox."""

    def __init__(self, sessions: SessionFactory, settings: Settings) -> None:
        self.sessions = sessions
        self.settings = settings
        self.sandbox = FakeSandbox()
        self.queue: list[tuple[UUID, float]] = []
        self.queue_down = False
        self.store = RunStore(sessions, settings)
        self.dispatcher = Dispatcher(sessions, self._send)
        self.providers = ProviderRegistry(ProviderSecrets(_env_file=None))
        with sessions.begin() as session:
            model_configs.seed_providers(session, settings)
            tasks.create_task(session, "set-x", task_metadata(), task_content())

    def _send(self, run_id: UUID, delay: float) -> None:
        if self.queue_down:
            raise ConnectionError("redis is down")
        self.queue.append((run_id, delay))

    def executor(self, store: RunStore | None = None) -> RunExecutor:
        return RunExecutor(
            store or self.store, self.providers, self.sandbox, self.dispatcher, self.settings
        )

    def create(self, *models: str, runs: int = 1, **options: Any) -> UUID:
        with self.sessions.begin() as session:
            benchmark, _ = benchmarks.create_benchmark(
                session,
                self.settings,
                version=tasks.get_version(session, "set-x"),
                models=[model_configs.get_model(session, name) for name in models],
                runs_per_model=runs,
                **options,
            )
            run_ids = [run.id for run in benchmark.runs]
        self.dispatcher.dispatch(run_ids)
        return benchmark.id

    def drain(self) -> None:
        while self.queue:
            run_id, delay = self.queue.pop(0)
            time.sleep(delay)
            self.executor().execute(run_id)

    def benchmark(self, benchmark_id: UUID) -> Benchmark:
        with self.sessions() as session:
            return session.get_one(Benchmark, benchmark_id)

    def runs(self, benchmark_id: UUID) -> list[BenchmarkRun]:
        with self.sessions() as session:
            query = select(BenchmarkRun).where(BenchmarkRun.benchmark_id == benchmark_id)
            return list(session.scalars(query.order_by(BenchmarkRun.run_index)))

    def attempts(self, run_id: UUID) -> list[ModelAttempt]:
        with self.sessions() as session:
            query = select(ModelAttempt).where(ModelAttempt.run_id == run_id)
            return list(session.scalars(query.order_by(ModelAttempt.attempt_number)))
