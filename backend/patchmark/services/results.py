"""Turns stored runs into summaries and exports."""

import csv
import io
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from patchmark.analytics.metrics import MetricValue, RunRecord, compute_metrics, proportion
from patchmark.core.database import count
from patchmark.core.errors import NotFoundError
from patchmark.models import (
    Benchmark,
    BenchmarkRun,
    BenchmarkTask,
    BenchmarkTaskVersion,
    ModelAttempt,
    ModelConfiguration,
)
from patchmark.models.base import utcnow
from patchmark.models.enums import (
    ArtifactKind,
    AttemptStatus,
    BenchmarkStatus,
    Difficulty,
    Outcome,
    RunStatus,
)
from patchmark.orchestration.state_machine import MODEL_ATTRIBUTABLE
from patchmark.providers.catalog import simulated_behaviour
from patchmark.schemas.common import ReadSchema

EXPORT_SCHEMA_VERSION = 1


class ModelSummary(BaseModel):
    configuration_name: str
    provider: str
    model: str
    is_simulated: bool
    # What a simulated model is built to do.
    behaviour: str | None
    planned_runs: int
    finished_runs: int
    # Finished runs that say nothing about the model, such as provider outages.
    excluded_runs: int
    outcomes: dict[Outcome, int]
    metrics: dict[str, MetricValue]


class BenchmarkSummary(ReadSchema):
    benchmark_id: UUID
    status: BenchmarkStatus
    models: list[ModelSummary]


def _runs_query(benchmark_id: UUID) -> Select[BenchmarkRun]:
    return (
        select(BenchmarkRun)
        .where(BenchmarkRun.benchmark_id == benchmark_id)
        .options(selectinload(BenchmarkRun.attempts), selectinload(BenchmarkRun.evaluation))
        # Creation order keeps models in the order they were selected.
        .order_by(BenchmarkRun.run_index, BenchmarkRun.created_at, BenchmarkRun.id)
    )


def load_runs(session: Session, benchmark_id: UUID) -> list[BenchmarkRun]:
    return list(session.scalars(_runs_query(benchmark_id)))


def list_runs(
    session: Session,
    benchmark_id: UUID,
    *,
    status: RunStatus | None = None,
    outcome: Outcome | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[BenchmarkRun], int]:
    """A page of runs, and the total."""
    query = _runs_query(benchmark_id)
    if status is not None:
        query = query.where(BenchmarkRun.status == status)
    if outcome is not None:
        query = query.where(BenchmarkRun.outcome == outcome)
    return list(session.scalars(query.limit(limit).offset(offset))), count(session, query)


def get_run(session: Session, run_id: UUID) -> BenchmarkRun:
    run = session.get(BenchmarkRun, run_id)
    if run is None:
        raise NotFoundError(f"run {run_id} does not exist")
    return run


def run_record(run: BenchmarkRun) -> RunRecord:
    assert run.outcome is not None
    answered = [a for a in run.attempts if a.status is AttemptStatus.SUCCEEDED]
    return RunRecord(
        outcome=run.outcome,
        attempt_count=run.attempt_count,
        latency_ms=answered[-1].latency_ms if answered else None,
        total_tokens=_total_tokens(run.attempts),
        cost_usd=run_cost(run.attempts),
        regression_detected=run.evaluation.regression_detected if run.evaluation else None,
    )


def _total_tokens(attempts: Sequence[ModelAttempt]) -> int | None:
    """None if a request that may have been processed did not report its usage."""
    total = 0
    for attempt in attempts:
        if attempt.input_tokens is not None and attempt.output_tokens is not None:
            total += attempt.input_tokens + attempt.output_tokens
        elif attempt.possibly_billed:
            return None
    return total if attempts else None


def run_cost(attempts: Sequence[ModelAttempt]) -> Decimal | None:
    total = Decimal(0)
    for attempt in attempts:
        if attempt.input_cost_usd is not None and attempt.output_cost_usd is not None:
            total += attempt.input_cost_usd + attempt.output_cost_usd
        elif attempt.pricing_id is None or attempt.possibly_billed:
            return None
    return total if attempts else None


def summarize(benchmark: Benchmark, runs: Sequence[BenchmarkRun]) -> BenchmarkSummary:
    groups: dict[str, list[BenchmarkRun]] = {}
    for run in runs:
        groups.setdefault(run.model_snapshot["configuration_name"], []).append(run)
    summaries = []
    for name, group in groups.items():
        records = [run_record(run) for run in group if run.outcome is not None]
        snapshot = group[0].model_snapshot
        summaries.append(
            ModelSummary(
                configuration_name=name,
                provider=snapshot["provider"],
                model=snapshot["model"],
                is_simulated=snapshot["is_simulated"],
                behaviour=simulated_behaviour(snapshot["provider"], snapshot["model"]),
                planned_runs=len(group),
                finished_runs=len(records),
                excluded_runs=sum(not record.attributable for record in records),
                outcomes=dict(Counter(record.outcome for record in records).most_common()),
                metrics=compute_metrics(records),
            )
        )
    return BenchmarkSummary(benchmark_id=benchmark.id, status=benchmark.status, models=summaries)


# --- all benchmarks together --------------------------------------------------------


class TaskHeading(BaseModel):
    id: str
    name: str
    version: int
    difficulty: Difficulty


class TaskResult(BaseModel):
    task: str
    passed: int
    # Runs that say something about the model, and finished runs that do not.
    judged_runs: int
    excluded_runs: int


class ModelResult(BaseModel):
    configuration_name: str
    provider: str
    model: str
    is_simulated: bool
    # What a simulated model is built to do.
    behaviour: str | None
    passed: int
    excluded_runs: int
    success_rate: MetricValue
    # Only the tasks this model has finished runs for.
    tasks: list[TaskResult]


class Overview(BaseModel):
    tasks: list[TaskHeading]
    models: list[ModelResult]


def overview(session: Session) -> Overview:
    """How every model did on the latest version of every task, over all benchmarks.
    Runs are pooled even if their output limit or temperature differed."""
    latest = (
        select(func.max(BenchmarkTaskVersion.version))
        .where(BenchmarkTaskVersion.task_id == BenchmarkTask.id)
        .correlate(BenchmarkTask)
        .scalar_subquery()
    )
    versions = (
        select(BenchmarkTaskVersion.id, BenchmarkTaskVersion.version, BenchmarkTask)
        .join(BenchmarkTask)
        .where(BenchmarkTask.archived_at.is_(None), BenchmarkTaskVersion.version == latest)
        .order_by(BenchmarkTask.slug)
    )
    tasks = {version_id: (task, number) for version_id, number, task in session.execute(versions)}

    counts: dict[UUID, dict[UUID, Counter[Outcome]]] = {}
    finished = (
        select(
            BenchmarkRun.model_configuration_id,
            Benchmark.task_version_id,
            BenchmarkRun.outcome,
            func.count(),
        )
        .join(Benchmark)
        .where(BenchmarkRun.outcome.is_not(None), Benchmark.task_version_id.in_(tasks))
        .group_by(
            BenchmarkRun.model_configuration_id, Benchmark.task_version_id, BenchmarkRun.outcome
        )
    )
    for model_id, version_id, outcome, number in session.execute(finished):
        assert outcome is not None
        counts.setdefault(model_id, {}).setdefault(version_id, Counter())[outcome] = number

    models = session.scalars(select(ModelConfiguration).where(ModelConfiguration.id.in_(counts)))
    results = [
        _model_result(
            model,
            [
                _task_result(task.slug, counts[model.id][version_id])
                for version_id, (task, _) in tasks.items()
                if version_id in counts[model.id]
            ],
        )
        for model in models
    ]
    return Overview(
        tasks=[
            TaskHeading(id=task.slug, name=task.name, version=number, difficulty=task.difficulty)
            for task, number in tasks.values()
        ],
        # Best first. A model without a judged run has no rate and comes last.
        models=sorted(results, key=_rank),
    )


def _rank(model: ModelResult) -> tuple[bool, float, str]:
    rate = model.success_rate.value
    return rate is None, -(rate or 0), model.configuration_name


def _task_result(task: str, outcomes: Counter[Outcome]) -> TaskResult:
    judged = sum(number for outcome, number in outcomes.items() if outcome in MODEL_ATTRIBUTABLE)
    return TaskResult(
        task=task,
        passed=outcomes[Outcome.PASSED],
        judged_runs=judged,
        excluded_runs=outcomes.total() - judged,
    )


def _model_result(model: ModelConfiguration, tasks: list[TaskResult]) -> ModelResult:
    passed = sum(task.passed for task in tasks)
    return ModelResult(
        configuration_name=model.name,
        provider=model.provider.name,
        model=model.model,
        is_simulated=model.provider.is_simulated,
        behaviour=simulated_behaviour(model.provider.name, model.model),
        passed=passed,
        excluded_runs=sum(task.excluded_runs for task in tasks),
        success_rate=proportion(passed, sum(task.judged_runs for task in tasks)),
        tasks=tasks,
    )


# --- export ----------------------------------------------------------------------


def export_json(session: Session, benchmark: Benchmark) -> dict[str, Any]:
    """A self-contained record of a benchmark. Hidden tests, reference solutions and
    credentials are never included."""
    runs = load_runs(session, benchmark.id)
    version = benchmark.task_version
    return {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "exported_at": _iso(utcnow()),
        "benchmark": {
            "id": str(benchmark.id),
            "name": benchmark.name,
            "status": benchmark.status,
            "runs_per_model": benchmark.runs_per_model,
            "budget_usd": _number(benchmark.budget_usd),
            "created_at": _iso(benchmark.created_at),
            "started_at": _iso(benchmark.started_at),
            "finished_at": _iso(benchmark.finished_at),
        },
        "task": {
            "id": version.task.slug,
            "version": version.version,
            "checksum": version.checksum,
            "source_checksum": version.source_checksum,
            "source_reference": version.source_reference,
            "definition": version.definition,
        },
        "prompt": {
            "template_version": benchmark.prompt_template_version,
            "checksum": benchmark.prompt_checksum,
            "text": benchmark.user_prompt,
        },
        "summary": summarize(benchmark, runs).model_dump(mode="json")["models"],
        "runs": [_export_run(run) for run in runs],
    }


def _export_run(run: BenchmarkRun) -> dict[str, Any]:
    patch = next((a.content for a in run.artifacts if a.kind is ArtifactKind.PATCH), None)
    evaluation = run.evaluation
    return {
        "id": str(run.id),
        "correlation_id": str(run.correlation_id),
        "run_index": run.run_index,
        "model": run.model_snapshot,
        "status": run.status,
        "outcome": run.outcome,
        "counts_towards_success_rate": run.outcome in MODEL_ATTRIBUTABLE,
        "error": run.error_message,
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "attempts": [
            {
                "number": attempt.attempt_number,
                "status": attempt.status,
                "request_id": attempt.provider_request_id,
                "reported_model": attempt.reported_model,
                "finish_reason": attempt.finish_reason,
                "input_tokens": attempt.input_tokens,
                "output_tokens": attempt.output_tokens,
                "latency_ms": attempt.latency_ms,
                "estimated_input_cost_usd": _number(attempt.input_cost_usd),
                "estimated_output_cost_usd": _number(attempt.output_cost_usd),
                "error_category": attempt.error_category,
                "error": attempt.error_message,
            }
            for attempt in run.attempts
        ],
        "patch": patch,
        "evaluation": evaluation.report if evaluation else None,
        "sandbox_image": evaluation.sandbox_image if evaluation else None,
        "sandbox_image_id": evaluation.sandbox_image_id if evaluation else None,
    }


def export_csv(session: Session, benchmark: Benchmark) -> str:
    """One row per run, for spreadsheets."""
    rows = []
    for run in load_runs(session, benchmark.id):
        record = run_record(run) if run.outcome else None
        rows.append(
            {
                "run_id": run.id,
                "configuration": _csv_text(run.model_snapshot["configuration_name"]),
                "model": _csv_text(run.model_snapshot["model"]),
                "simulated": run.model_snapshot["is_simulated"],
                "run_index": run.run_index,
                "status": run.status,
                "outcome": run.outcome,
                "attempts": run.attempt_count,
                "latency_ms": record.latency_ms if record else None,
                "total_tokens": record.total_tokens if record else None,
                "estimated_cost_usd": record.cost_usd if record else None,
                "tests_total": run.evaluation.tests_total if run.evaluation else None,
                "tests_passed": run.evaluation.tests_passed if run.evaluation else None,
                "regression_detected": record.regression_detected if record else None,
            }
        )
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def _csv_text(value: str) -> str:
    """Stop spreadsheets from running user-chosen names as formulas."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@")) else value


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None
