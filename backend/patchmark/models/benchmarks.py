import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from patchmark.models.base import Base, CreatedAt, Json, Money, UuidPk, enum_column
from patchmark.models.enums import (
    ArtifactKind,
    AttemptStatus,
    BenchmarkStatus,
    Outcome,
    RunStatus,
)
from patchmark.models.tasks import BenchmarkTaskVersion


class Benchmark(Base):
    """A batch evaluation of one or more model configurations on one task version."""

    __tablename__ = "benchmarks"
    __table_args__ = (
        CheckConstraint("expected_run_count > 0", name="expected_runs_positive"),
        CheckConstraint(
            "completed_run_count + failed_run_count <= expected_run_count", name="run_counts"
        ),
        CheckConstraint("budget_usd IS NULL OR budget_usd > 0", name="budget_positive"),
        Index("ix_benchmarks_created_at", "created_at"),
    )

    id: Mapped[UuidPk]
    task_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("benchmark_task_versions.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[BenchmarkStatus] = mapped_column(
        enum_column(BenchmarkStatus, "status"), default=BenchmarkStatus.PENDING
    )
    runs_per_model: Mapped[int]
    expected_run_count: Mapped[int]
    # Runs that reached `completed`, and runs that ended any other way.
    completed_run_count: Mapped[int] = mapped_column(default=0)
    failed_run_count: Mapped[int] = mapped_column(default=0)
    budget_usd: Mapped[Decimal | None] = mapped_column(Money)
    # The exact prompt every run in this benchmark receives.
    prompt_template_version: Mapped[str] = mapped_column(String(40))
    user_prompt: Mapped[str] = mapped_column(Text)
    prompt_checksum: Mapped[str] = mapped_column(String(64))
    # Lets a client retry creation without starting a second benchmark.
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    created_at: Mapped[CreatedAt]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]

    task_version: Mapped[BenchmarkTaskVersion] = relationship()
    runs: Mapped[list["BenchmarkRun"]] = relationship(back_populates="benchmark")


class BenchmarkRun(Base):
    """One independently generated solution."""

    __tablename__ = "benchmark_runs"
    __table_args__ = (
        UniqueConstraint("benchmark_id", "model_configuration_id", "run_index"),
        CheckConstraint("run_index >= 1", name="run_index_positive"),
        # A run has an outcome exactly when it has finished.
        CheckConstraint(
            "(status IN ('completed','failed','timed_out','cancelled'))"
            " = (outcome IS NOT NULL AND finished_at IS NOT NULL)",
            name="terminal_has_outcome",
        ),
        Index(
            "ix_benchmark_runs_open",
            "status",
            "next_attempt_at",
            postgresql_where=text("finished_at IS NULL"),
        ),
        Index("ix_benchmark_runs_finished_at", "finished_at"),
    )

    id: Mapped[UuidPk]
    benchmark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmarks.id"))
    model_configuration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_configurations.id"), index=True
    )
    # Provider, model and parameters as they were when the benchmark was created.
    model_snapshot: Mapped[Json]
    run_index: Mapped[int]
    status: Mapped[RunStatus] = mapped_column(
        enum_column(RunStatus, "status"), default=RunStatus.PENDING
    )
    outcome: Mapped[Outcome | None] = mapped_column(enum_column(Outcome, "outcome"))
    error_message: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[uuid.UUID] = mapped_column(default=uuid.uuid4)

    # Provider requests made for this run.
    attempt_count: Mapped[int] = mapped_column(default=0)
    # Sandbox executions lost to infrastructure problems.
    sandbox_failure_count: Mapped[int] = mapped_column(default=0)
    # Times any worker picked this run up. Bounds crash loops.
    claim_count: Mapped[int] = mapped_column(default=0)
    claim_token: Mapped[uuid.UUID | None]
    lease_expires_at: Mapped[datetime | None]
    next_attempt_at: Mapped[datetime | None]
    last_dispatched_at: Mapped[datetime | None]

    created_at: Mapped[CreatedAt]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]

    benchmark: Mapped[Benchmark] = relationship(back_populates="runs")
    attempts: Mapped[list["ModelAttempt"]] = relationship(order_by="ModelAttempt.attempt_number")
    artifacts: Mapped[list["GeneratedArtifact"]] = relationship()
    evaluation: Mapped["EvaluationResult | None"] = relationship()


class ModelAttempt(Base):
    """One request to a provider. Written before the request is sent, so a crash
    leaves evidence of a possibly billed call."""

    __tablename__ = "model_attempts"
    __table_args__ = (UniqueConstraint("run_id", "attempt_number"),)

    id: Mapped[UuidPk]
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmark_runs.id"))
    attempt_number: Mapped[int]
    status: Mapped[AttemptStatus] = mapped_column(
        enum_column(AttemptStatus, "status"), default=AttemptStatus.STARTED
    )
    provider_request_id: Mapped[str | None] = mapped_column(String(200))
    reported_model: Mapped[str | None] = mapped_column(String(200))
    finish_reason: Mapped[str | None] = mapped_column(String(60))
    # Null means the provider did not report usage, which is not the same as zero.
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    latency_ms: Mapped[int | None]
    error_category: Mapped[Outcome | None] = mapped_column(enum_column(Outcome, "error_category"))
    error_message: Mapped[str | None] = mapped_column(Text)
    # False only when the provider certainly did not process the request. If this is
    # true and usage is unknown, the run's tokens and cost are unknown too.
    possibly_billed: Mapped[bool] = mapped_column(default=True, server_default=true())
    pricing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pricing_configurations.id"))
    # Upper bound held against the budget until the real cost is known.
    reserved_cost_usd: Mapped[Decimal | None] = mapped_column(Money)
    input_cost_usd: Mapped[Decimal | None] = mapped_column(Money)
    output_cost_usd: Mapped[Decimal | None] = mapped_column(Money)
    started_at: Mapped[CreatedAt]
    finished_at: Mapped[datetime | None]


class GeneratedArtifact(Base):
    __tablename__ = "generated_artifacts"
    __table_args__ = (UniqueConstraint("run_id", "kind"),)

    id: Mapped[UuidPk]
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmark_runs.id"))
    kind: Mapped[ArtifactKind] = mapped_column(enum_column(ArtifactKind, "kind"))
    content: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    truncated: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[CreatedAt]


class EvaluationResult(Base):
    """Measured results. Frequently queried numbers are columns; the complete
    per-evaluator output is in `report`."""

    __tablename__ = "evaluation_results"

    id: Mapped[UuidPk]
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmark_runs.id"), unique=True)
    patch_applied: Mapped[bool]
    tests_total: Mapped[int | None]
    tests_passed: Mapped[int | None]
    # Null when the task defines no regression suite or it did not run.
    regression_detected: Mapped[bool | None]
    sandbox_duration_ms: Mapped[int | None]
    sandbox_image: Mapped[str | None] = mapped_column(String(300))
    sandbox_image_id: Mapped[str | None] = mapped_column(String(100))
    report: Mapped[Json]
    created_at: Mapped[CreatedAt]
