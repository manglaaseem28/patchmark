"""Creating and finding benchmarks."""

import hashlib
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer, joinedload

from patchmark.core.config import Settings
from patchmark.core.database import count
from patchmark.core.errors import InvalidRequestError, NotFoundError
from patchmark.models import (
    Benchmark,
    BenchmarkRun,
    BenchmarkTask,
    BenchmarkTaskVersion,
    ModelConfiguration,
)
from patchmark.models.base import utcnow
from patchmark.models.enums import BenchmarkStatus
from patchmark.orchestration.pricing import current_price, worst_case_cost
from patchmark.orchestration.prompts import SYSTEM_PROMPT, TEMPLATE_VERSION, render_prompt
from patchmark.schemas.common import Usd
from patchmark.schemas.model_snapshot import ModelSnapshot
from patchmark.services.model_configs import check_parameters


def get_benchmark(session: Session, benchmark_id: UUID) -> Benchmark:
    benchmark = session.get(Benchmark, benchmark_id)
    if benchmark is None:
        raise NotFoundError(f"benchmark {benchmark_id} does not exist")
    return benchmark


def list_benchmarks(
    session: Session,
    *,
    status: BenchmarkStatus | None = None,
    task: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Benchmark], int]:
    """A page of benchmarks, newest first, and the total."""
    version = joinedload(Benchmark.task_version)
    query = select(Benchmark).order_by(Benchmark.created_at.desc(), Benchmark.id)
    if status is not None:
        query = query.where(Benchmark.status == status)
    if task is not None:
        query = query.where(
            Benchmark.task_version_id.in_(
                select(BenchmarkTaskVersion.id)
                .join(BenchmarkTask)
                .where(BenchmarkTask.slug == task)
            )
        )
    page = (
        query.limit(limit)
        .offset(offset)
        .options(
            # Leave the prompt and the task's files in the database.
            defer(Benchmark.user_prompt),
            version.load_only(BenchmarkTaskVersion.version, BenchmarkTaskVersion.task_id),
            version.joinedload(BenchmarkTaskVersion.task),
        )
    )
    return list(session.scalars(page)), count(session, query)


def create_benchmark(
    session: Session,
    settings: Settings,
    *,
    version: BenchmarkTaskVersion,
    models: Sequence[ModelConfiguration],
    runs_per_model: int,
    name: str | None = None,
    max_output_tokens: int | None = None,
    temperature: float | None = None,
    budget_usd: Decimal | None = None,
    idempotency_key: str | None = None,
) -> tuple[Benchmark, bool]:
    """Plan every run of a benchmark. The caller commits, then dispatches the runs.
    Returns the benchmark and whether it is new; the same idempotency key always
    returns the same benchmark."""
    if idempotency_key:
        # Two requests with one key take turns, so the second finds the first's benchmark.
        lock = func.pg_advisory_xact_lock(func.hashtextextended(idempotency_key, 0))
        session.execute(select(lock))
        existing = session.scalar(
            select(Benchmark).where(Benchmark.idempotency_key == idempotency_key)
        )
        if existing:
            return existing, False
    if budget_usd is not None and budget_usd <= 0:
        raise InvalidRequestError("the budget must be more than zero")
    snapshots = _plan(settings, version, models, runs_per_model, max_output_tokens, temperature)
    if budget_usd is not None:
        _require_prices(session, snapshots)

    prompt = render_prompt(version)
    benchmark = Benchmark(
        task_version_id=version.id,
        name=name or f"{version.task.name} v{version.version}",
        runs_per_model=runs_per_model,
        expected_run_count=len(models) * runs_per_model,
        budget_usd=budget_usd,
        prompt_template_version=TEMPLATE_VERSION,
        user_prompt=prompt,
        prompt_checksum=hashlib.sha256(prompt.encode()).hexdigest(),
        idempotency_key=idempotency_key,
        # Interleave models, so a slow start or an outage affects them equally.
        runs=[
            BenchmarkRun(
                model_configuration_id=model.id,
                model_snapshot=snapshot.model_dump(),
                run_index=index,
            )
            for index in range(1, runs_per_model + 1)
            for model, snapshot in zip(models, snapshots, strict=True)
        ],
    )
    session.add(benchmark)
    session.flush()
    return benchmark, True


class ModelCost(BaseModel):
    configuration_name: str
    # None if the model has no price.
    worst_case_usd: Usd | None


class CostEstimate(BaseModel):
    run_count: int
    # None if any model has no price.
    worst_case_usd: Usd | None
    models: list[ModelCost]


def estimate_cost(
    session: Session,
    settings: Settings,
    *,
    version: BenchmarkTaskVersion,
    models: Sequence[ModelConfiguration],
    runs_per_model: int,
    max_output_tokens: int | None = None,
    temperature: float | None = None,
) -> CostEstimate:
    """The most a benchmark can cost if every run uses its whole output limit. Requests
    that are repeated after a failure can add to it; only a budget is a hard limit."""
    snapshots = _plan(settings, version, models, runs_per_model, max_output_tokens, temperature)
    prompt = render_prompt(version)
    costs: list[Decimal | None] = []
    for snapshot in snapshots:
        price = current_price(session, snapshot.provider, snapshot.model, utcnow())
        text = snapshot.system_prompt + prompt
        costs.append(
            worst_case_cost(price, text, snapshot.max_output_tokens) * runs_per_model
            if price
            else None
        )
    known = [cost for cost in costs if cost is not None]
    return CostEstimate(
        run_count=len(models) * runs_per_model,
        worst_case_usd=float(sum(known)) if len(known) == len(costs) else None,
        models=[
            ModelCost(configuration_name=snapshot.configuration_name, worst_case_usd=cost)
            for snapshot, cost in zip(snapshots, costs, strict=True)
        ],
    )


def _plan(
    settings: Settings,
    version: BenchmarkTaskVersion,
    models: Sequence[ModelConfiguration],
    runs_per_model: int,
    max_output_tokens: int | None,
    temperature: float | None,
) -> list[ModelSnapshot]:
    """Check a benchmark before it exists, and freeze its models."""
    if not models:
        raise InvalidRequestError("select at least one model")
    if len({model.id for model in models}) != len(models):
        raise InvalidRequestError("each model can be selected only once")
    if not 1 <= runs_per_model <= settings.max_runs_per_model:
        raise InvalidRequestError(f"runs per model must be 1 to {settings.max_runs_per_model}")
    if version.task.archived_at:
        raise InvalidRequestError("the task is archived")
    return [_snapshot(model, settings, max_output_tokens, temperature) for model in models]


def _snapshot(
    model: ModelConfiguration,
    settings: Settings,
    max_output_tokens: int | None,
    temperature: float | None,
) -> ModelSnapshot:
    if model.archived_at:
        raise InvalidRequestError(f"model configuration {model.name!r} is archived")
    temperature = model.temperature if temperature is None else temperature
    check_parameters(model.provider.name, model.model, temperature, model.provider_settings)
    return ModelSnapshot(
        configuration_name=model.name,
        provider=model.provider.name,
        model=model.model,
        is_simulated=model.provider.is_simulated,
        max_output_tokens=max_output_tokens or model.max_output_tokens,
        temperature=temperature,
        system_prompt=model.system_prompt or SYSTEM_PROMPT,
        timeout_seconds=settings.generation_timeout_seconds,
        provider_settings=model.provider_settings,
    )


def _require_prices(session: Session, snapshots: Sequence[ModelSnapshot]) -> None:
    """A budget cannot be enforced against an unknown price."""
    missing = [
        snapshot.configuration_name
        for snapshot in snapshots
        if current_price(session, snapshot.provider, snapshot.model, utcnow()) is None
    ]
    if missing:
        raise InvalidRequestError(f"a budget needs a price for: {', '.join(missing)}")
