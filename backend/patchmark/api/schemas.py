"""Request and response bodies. A task never includes its hidden tests or mock patches."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from patchmark.models import (
    Benchmark,
    BenchmarkRun,
    BenchmarkTask,
    BenchmarkTaskVersion,
    Comparison,
    ModelConfiguration,
)
from patchmark.models.enums import (
    ArtifactKind,
    AttemptStatus,
    BenchmarkStatus,
    Category,
    Difficulty,
    Outcome,
    PreferenceChoice,
    PreferenceReason,
    RunStatus,
)
from patchmark.orchestration.state_machine import MODEL_ATTRIBUTABLE
from patchmark.providers.catalog import simulated_behaviour
from patchmark.schemas.common import NonEmpty, ReadSchema, Schema, ShortText, Slug, Usd
from patchmark.schemas.manifest import TaskDefinition, TaskMetadata, TaskVersionContent
from patchmark.services.results import run_record
from patchmark.services.system import Activity, DatabaseState, WorkerReport

Tokens = Annotated[int, Field(ge=1, le=1_000_000)]
Temperature = Annotated[float, Field(ge=0, le=2)]
# As precise and as large as the database column.
Price = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=8)]


# --- tasks -----------------------------------------------------------------------


class TaskCreate(TaskMetadata, TaskVersionContent):
    """A task and its first version."""

    id: Slug

    def metadata(self) -> TaskMetadata:
        return TaskMetadata(**self.model_dump(include=set(TaskMetadata.model_fields)))

    def content(self) -> TaskVersionContent:
        return TaskVersionContent(**self.model_dump(include=set(TaskVersionContent.model_fields)))


class TaskUpdate(Schema):
    """Only the fields to change. What is evaluated needs a new version instead."""

    name: ShortText | None = None
    description: Annotated[NonEmpty, Field(max_length=5_000)] | None = None
    difficulty: Difficulty | None = None
    category: Category | None = None
    tags: Annotated[list[Slug], Field(max_length=20)] | None = None
    archived: bool | None = None

    @model_validator(mode="after")
    def _no_nulls(self) -> Self:
        if empty := sorted(f for f in self.model_fields_set if getattr(self, f) is None):
            raise ValueError(f"cannot be null: {', '.join(empty)}")
        return self


class TaskRead(BaseModel):
    id: str
    name: str
    description: str
    language: str
    difficulty: Difficulty
    category: Category
    tags: list[str]
    archived: bool
    latest_version: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, task: BenchmarkTask, latest_version: int) -> Self:
        return cls(
            id=task.slug,
            name=task.name,
            description=task.description,
            language=task.language,
            difficulty=task.difficulty,
            category=task.category,
            tags=task.tags,
            archived=task.archived_at is not None,
            latest_version=latest_version,
            created_at=task.created_at,
            updated_at=task.updated_at,
        )


class TaskVersionSummary(ReadSchema):
    version: int
    checksum: str
    source_reference: str | None
    created_at: datetime


class TaskVersionRead(TaskVersionSummary):
    problem_statement: str
    expected_behavior: str
    definition: TaskDefinition
    source_files: dict[str, str]
    # Paths only: these files are hidden from models, so keep them out of clients too.
    evaluation_paths: list[str]

    @classmethod
    def of(cls, version: BenchmarkTaskVersion) -> Self:
        return cls(
            version=version.version,
            checksum=version.checksum,
            source_reference=version.source_reference,
            created_at=version.created_at,
            problem_statement=version.problem_statement,
            expected_behavior=version.expected_behavior,
            definition=TaskDefinition.model_validate(version.definition),
            source_files=version.source_files,
            evaluation_paths=sorted(version.evaluation_files),
        )


# --- models and prices -------------------------------------------------------------


class ProviderRead(BaseModel):
    name: str
    display_name: str
    is_simulated: bool
    supports_temperature: bool
    # The model IDs it accepts. Null means any.
    models: list[str] | None
    # Optional settings and the values they accept.
    settings: dict[str, list[str]]
    credential_env_var: str | None
    # As last reported by the worker. Null if no worker has reported yet.
    credential_set: bool | None


class ModelCreate(Schema):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    provider: str
    model: ShortText
    max_output_tokens: Tokens | None = None
    temperature: Temperature | None = None
    system_prompt: Annotated[NonEmpty, Field(max_length=20_000)] | None = None
    provider_settings: Annotated[dict[str, Any], Field(default_factory=dict)]


class ModelRead(BaseModel):
    name: str
    provider: str
    model: str
    is_simulated: bool
    # What a simulated model is built to do.
    behaviour: str | None
    max_output_tokens: int
    temperature: float | None
    system_prompt: str | None
    provider_settings: dict[str, Any]
    archived: bool
    created_at: datetime

    @classmethod
    def of(cls, model: ModelConfiguration) -> Self:
        return cls(
            name=model.name,
            provider=model.provider.name,
            model=model.model,
            is_simulated=model.provider.is_simulated,
            behaviour=simulated_behaviour(model.provider.name, model.model),
            max_output_tokens=model.max_output_tokens,
            temperature=model.temperature,
            system_prompt=model.system_prompt,
            provider_settings=model.provider_settings,
            archived=model.archived_at is not None,
            created_at=model.created_at,
        )


class PriceCreate(Schema):
    """USD per million tokens. Applies to future runs; earlier costs do not change."""

    provider: str
    model: ShortText
    input_per_million: Price
    output_per_million: Price
    source_note: Annotated[str, Field(max_length=300)] | None = None


class PriceRead(ReadSchema):
    id: UUID
    provider: str
    model: str
    input_per_million: Usd
    output_per_million: Usd
    source_note: str | None
    effective_from: datetime


# --- benchmarks ----------------------------------------------------------------------


class BenchmarkPlan(Schema):
    task: Slug
    # The latest version if left out.
    task_version: Annotated[int, Field(ge=1)] | None = None
    models: Annotated[list[str], Field(min_length=1, max_length=20)]
    runs_per_model: Annotated[int, Field(ge=1)] = 3
    max_output_tokens: Tokens | None = None
    temperature: Temperature | None = None


class BenchmarkCreate(BenchmarkPlan):
    name: ShortText | None = None
    budget_usd: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=8)] | None = None


class BenchmarkRead(BaseModel):
    id: UUID
    name: str
    status: BenchmarkStatus
    task: str
    task_version: int
    runs_per_model: int
    expected_run_count: int
    # Runs whose tests reached a verdict, and runs that ended any other way.
    completed_run_count: int
    failed_run_count: int
    budget_usd: Usd | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def of(cls, benchmark: Benchmark) -> Self:
        return cls(
            id=benchmark.id,
            name=benchmark.name,
            status=benchmark.status,
            task=benchmark.task_version.task.slug,
            task_version=benchmark.task_version.version,
            runs_per_model=benchmark.runs_per_model,
            expected_run_count=benchmark.expected_run_count,
            completed_run_count=benchmark.completed_run_count,
            failed_run_count=benchmark.failed_run_count,
            budget_usd=None if benchmark.budget_usd is None else float(benchmark.budget_usd),
            created_at=benchmark.created_at,
            started_at=benchmark.started_at,
            finished_at=benchmark.finished_at,
        )


# --- runs --------------------------------------------------------------------------


class RunRead(BaseModel):
    id: UUID
    benchmark_id: UUID
    configuration_name: str
    model: str
    is_simulated: bool
    run_index: int
    status: RunStatus
    outcome: Outcome | None
    counts_towards_success_rate: bool
    error: str | None
    attempt_count: int
    # Null means unknown, never zero.
    latency_ms: int | None
    total_tokens: int | None
    estimated_cost_usd: Usd | None
    tests_total: int | None
    tests_passed: int | None
    regression_detected: bool | None
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def fields_of(cls, run: BenchmarkRun) -> dict[str, Any]:
        record = run_record(run) if run.outcome else None
        evaluation = run.evaluation
        return {
            "id": run.id,
            "benchmark_id": run.benchmark_id,
            "configuration_name": run.model_snapshot["configuration_name"],
            "model": run.model_snapshot["model"],
            "is_simulated": run.model_snapshot["is_simulated"],
            "run_index": run.run_index,
            "status": run.status,
            "outcome": run.outcome,
            "counts_towards_success_rate": run.outcome in MODEL_ATTRIBUTABLE,
            "error": run.error_message,
            "attempt_count": run.attempt_count,
            "latency_ms": record.latency_ms if record else None,
            "total_tokens": record.total_tokens if record else None,
            "estimated_cost_usd": record.cost_usd if record else None,
            "tests_total": evaluation.tests_total if evaluation else None,
            "tests_passed": evaluation.tests_passed if evaluation else None,
            "regression_detected": evaluation.regression_detected if evaluation else None,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
        }

    @classmethod
    def of(cls, run: BenchmarkRun) -> Self:
        return cls(**cls.fields_of(run))


class AttemptRead(ReadSchema):
    attempt_number: int
    status: AttemptStatus
    provider_request_id: str | None
    reported_model: str | None
    finish_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    input_cost_usd: Usd | None
    output_cost_usd: Usd | None
    error_category: Outcome | None
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None


class RunDetail(RunRead):
    correlation_id: UUID
    # Everything about the model that affected this run, as it was at the time.
    model_snapshot: dict[str, Any]
    attempts: list[AttemptRead]

    @classmethod
    def of(cls, run: BenchmarkRun) -> Self:
        return cls(
            **cls.fields_of(run),
            correlation_id=run.correlation_id,
            model_snapshot=run.model_snapshot,
            attempts=[AttemptRead.model_validate(attempt) for attempt in run.attempts],
        )


class ArtifactRead(ReadSchema):
    """Untrusted model or test output. Show it as text, never as HTML."""

    kind: ArtifactKind
    content: str
    size_bytes: int
    sha256: str
    truncated: bool


class EvaluationRead(ReadSchema):
    patch_applied: bool
    tests_total: int | None
    tests_passed: int | None
    regression_detected: bool | None
    sandbox_duration_ms: int | None
    sandbox_image: str | None
    sandbox_image_id: str | None
    report: dict[str, Any]


# --- blind comparisons ---------------------------------------------------------------


class ComparisonCreate(Schema):
    # Only solutions from this benchmark. From all benchmarks if left out.
    benchmark_id: UUID | None = None
    # The comparison that was just skipped, so that it does not come back at once.
    skip: UUID | None = None


class PreferenceCreate(Schema):
    choice: PreferenceChoice
    reasons: Annotated[list[PreferenceReason], Field(default_factory=list, max_length=20)]
    comment: Annotated[NonEmpty, Field(max_length=5_000)] | None = None


class PreferenceRead(ReadSchema):
    choice: PreferenceChoice
    reasons: list[PreferenceReason]
    comment: str | None
    created_at: datetime


class SolutionTest(BaseModel):
    suite: Literal["target", "regression"]
    name: str
    outcome: Literal["passed", "failed", "error", "skipped"]
    message: str


class Solution(BaseModel):
    """Untrusted model output. Show it as text, never as HTML."""

    patch: str
    outcome: Outcome
    tests: list[SolutionTest]
    # Who wrote it. Null until the comparison has been judged.
    run: RunRead | None

    @classmethod
    def of(cls, run: BenchmarkRun, *, reveal: bool) -> Self:
        assert run.outcome is not None
        report = run.evaluation.report if run.evaluation else {}
        suites: dict[Literal["target", "regression"], Any] = {
            "target": (report.get("functional") or {}).get("target"),
            "regression": (report.get("regression") or {}).get("existing"),
        }
        return cls(
            patch=next(a.content for a in run.artifacts if a.kind is ArtifactKind.PATCH),
            outcome=run.outcome,
            tests=[
                SolutionTest(
                    suite=suite,
                    name=test["name"],
                    outcome=test["outcome"],
                    message=test.get("message", ""),
                )
                for suite, result in suites.items()
                for test in (result or {}).get("tests", [])
            ],
            run=RunRead.of(run) if reveal else None,
        )


class ComparisonRead(BaseModel):
    """Until it is judged, this holds nothing that says which model wrote a solution. That
    includes the benchmark, the runs, and their time, tokens and cost."""

    id: UUID
    task: str
    task_name: str
    task_version: int
    problem_statement: str
    expected_behavior: str
    # Both solutions come from simulated models, or neither does.
    is_simulated: bool
    left: Solution
    right: Solution
    preference: PreferenceRead | None
    created_at: datetime

    @classmethod
    def of(cls, comparison: Comparison) -> Self:
        version = comparison.left_run.benchmark.task_version
        preference = comparison.preference
        reveal = preference is not None
        return cls(
            id=comparison.id,
            task=version.task.slug,
            task_name=version.task.name,
            task_version=version.version,
            problem_statement=version.problem_statement,
            expected_behavior=version.expected_behavior,
            is_simulated=comparison.left_run.model_snapshot["is_simulated"],
            left=Solution.of(comparison.left_run, reveal=reveal),
            right=Solution.of(comparison.right_run, reveal=reveal),
            preference=PreferenceRead.model_validate(preference) if preference else None,
            created_at=comparison.created_at,
        )


class JudgedComparison(PreferenceRead):
    """One line in the list of past judgements."""

    id: UUID
    benchmark: str
    left_model: str
    right_model: str
    is_simulated: bool

    @classmethod
    def of_comparison(cls, comparison: Comparison) -> Self:
        assert comparison.preference is not None
        left, right = comparison.left_run.model_snapshot, comparison.right_run.model_snapshot
        return cls(
            **PreferenceRead.model_validate(comparison.preference).model_dump(),
            id=comparison.id,
            benchmark=comparison.left_run.benchmark.name,
            left_model=left["configuration_name"],
            right_model=right["configuration_name"],
            is_simulated=left["is_simulated"],
        )


# --- system --------------------------------------------------------------------------


class Health(BaseModel):
    status: str = "ok"


class Readiness(BaseModel):
    ready: bool
    database: DatabaseState
    # Benchmarks are still accepted without the queue, and start once it is back.
    queue_reachable: bool


class Limits(BaseModel):
    max_runs_per_model: int
    default_max_output_tokens: int
    generation_timeout_seconds: int


class SystemStatus(BaseModel):
    version: str
    queue_reachable: bool
    worker: WorkerReport
    activity: Activity
    limits: Limits
