import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Response

from patchmark.analytics.metrics import MetricDefinition, metric_definitions
from patchmark.api.dependencies import Injected, Limit, Offset
from patchmark.api.schemas import BenchmarkCreate, BenchmarkPlan, BenchmarkRead, RunRead
from patchmark.models.enums import BenchmarkStatus, Outcome, RunStatus
from patchmark.orchestration.dispatch import Dispatcher
from patchmark.orchestration.store import RunStore
from patchmark.reports.page import render_page
from patchmark.schemas.common import Page
from patchmark.services import benchmarks, model_configs, results, tasks
from patchmark.services.benchmarks import CostEstimate
from patchmark.services.results import BenchmarkSummary, Overview

router = APIRouter(tags=["benchmarks"])


@router.get("/metrics")
def list_metrics() -> list[MetricDefinition]:
    """What the numbers in a summary mean."""
    return metric_definitions()


@router.get("/results")
def get_results(services: Injected) -> Overview:
    """How every model did on the latest version of every task, over all benchmarks."""
    with services.sessions() as session:
        return results.overview(session)


@router.post("/benchmarks/estimate")
def estimate_benchmark(services: Injected, body: BenchmarkPlan) -> CostEstimate:
    """The most these runs can cost at your prices. Starts nothing."""
    with services.sessions() as session:
        return benchmarks.estimate_cost(
            session,
            services.settings,
            version=tasks.get_version(session, body.task, body.task_version),
            models=[model_configs.get_model(session, name) for name in body.models],
            runs_per_model=body.runs_per_model,
            max_output_tokens=body.max_output_tokens,
            temperature=body.temperature,
        )


@router.post(
    "/benchmarks",
    status_code=201,
    responses={200: {"description": "The benchmark this Idempotency-Key already created"}},
)
def create_benchmark(
    services: Injected,
    body: BenchmarkCreate,
    response: Response,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=200)] = None,
) -> BenchmarkRead:
    """Plan and queue every run. If the queue is down, the runs start once it is back."""
    with services.sessions.begin() as session:
        benchmark, created = benchmarks.create_benchmark(
            session,
            services.settings,
            version=tasks.get_version(session, body.task, body.task_version),
            models=[model_configs.get_model(session, name) for name in body.models],
            runs_per_model=body.runs_per_model,
            name=body.name,
            max_output_tokens=body.max_output_tokens,
            temperature=body.temperature,
            budget_usd=body.budget_usd,
            idempotency_key=idempotency_key,
        )
        run_ids = [run.id for run in benchmark.runs] if created else []
        result = BenchmarkRead.of(benchmark)
    Dispatcher(services.sessions, services.send_run).dispatch(run_ids)
    if not created:
        response.status_code = 200
    return result


@router.get("/benchmarks")
def list_benchmarks(
    services: Injected,
    status: BenchmarkStatus | None = None,
    task: str | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[BenchmarkRead]:
    with services.sessions() as session:
        rows, total = benchmarks.list_benchmarks(
            session, status=status, task=task, limit=limit, offset=offset
        )
        items = [BenchmarkRead.of(benchmark) for benchmark in rows]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/benchmarks/{benchmark_id}")
def get_benchmark(services: Injected, benchmark_id: UUID) -> BenchmarkRead:
    with services.sessions() as session:
        return BenchmarkRead.of(benchmarks.get_benchmark(session, benchmark_id))


@router.post("/benchmarks/{benchmark_id}/cancel")
def cancel_benchmark(services: Injected, benchmark_id: UUID) -> BenchmarkRead:
    """Runs in progress stop at their next checkpoint. A finished benchmark stays as it is."""
    store = RunStore(services.sessions, services.settings)
    with services.sessions.begin() as session:
        benchmarks.get_benchmark(session, benchmark_id)
        return BenchmarkRead.of(store.cancel(session, benchmark_id))


@router.get("/benchmarks/{benchmark_id}/summary")
def get_summary(services: Injected, benchmark_id: UUID) -> BenchmarkSummary:
    with services.sessions() as session:
        benchmark = benchmarks.get_benchmark(session, benchmark_id)
        return results.summarize(benchmark, results.load_runs(session, benchmark_id))


@router.get("/benchmarks/{benchmark_id}/runs")
def list_runs(
    services: Injected,
    benchmark_id: UUID,
    status: RunStatus | None = None,
    outcome: Outcome | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[RunRead]:
    with services.sessions() as session:
        benchmarks.get_benchmark(session, benchmark_id)
        rows, total = results.list_runs(
            session, benchmark_id, status=status, outcome=outcome, limit=limit, offset=offset
        )
        items = [RunRead.of(run) for run in rows]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/benchmarks/{benchmark_id}/export", response_class=Response)
def export_benchmark(
    services: Injected, benchmark_id: UUID, format: Literal["json", "csv", "html"] = "json"
) -> Response:
    """Every run, as a file. `html` is the results page to share."""
    with services.sessions() as session:
        benchmark = benchmarks.get_benchmark(session, benchmark_id)
        if format == "csv":
            content, media_type = results.export_csv(session, benchmark), "text/csv"
        elif format == "html":
            runs = results.load_runs(session, benchmark_id)
            content, media_type = render_page([(benchmark, runs)], benchmark.name), "text/html"
        else:
            content = json.dumps(results.export_json(session, benchmark), indent=2)
            media_type = "application/json"
    name = f"patchmark-{benchmark_id}.{format}"
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
