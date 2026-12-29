"""The `patchmark` command. Calls the same services as the API; business rules do
not belong here."""

import json
import logging
import re
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape
from sqlalchemy import String, cast, select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from patchmark.cli.output import console, errors, markdown_report, print_report, table
from patchmark.core.config import get_settings
from patchmark.core.database import get_session_factory, session_scope
from patchmark.core.errors import AppError, InvalidRequestError, NotFoundError
from patchmark.models import (
    Benchmark,
    BenchmarkTask,
    ModelConfiguration,
    PricingConfiguration,
)
from patchmark.models.enums import BenchmarkStatus

app = typer.Typer(no_args_is_help=True, help="Evaluate AI coding assistants on real tasks.")
tasks_app = typer.Typer(no_args_is_help=True, help="Manage benchmark tasks.")
models_app = typer.Typer(no_args_is_help=True, help="Manage model configurations.")
prices_app = typer.Typer(no_args_is_help=True, help="Manage the prices used for cost estimates.")
benchmark_app = typer.Typer(no_args_is_help=True, help="Follow and control benchmarks.")
app.add_typer(tasks_app, name="tasks")
app.add_typer(models_app, name="models")
app.add_typer(prices_app, name="prices")
app.add_typer(benchmark_app, name="benchmark")


@app.callback()
def _configure() -> None:
    # The CLI prints its own messages; log records are for the API and the worker.
    logging.getLogger("patchmark").addHandler(logging.NullHandler())


FINISHED = (BenchmarkStatus.COMPLETED, BenchmarkStatus.CANCELLED)
BenchmarkId = Annotated[str, typer.Argument(help="Benchmark ID, or its first characters.")]


class ReportFormat(StrEnum):
    TABLE = "table"
    MARKDOWN = "markdown"


class ExportFormat(StrEnum):
    JSON = "json"
    CSV = "csv"


@contextmanager
def _session() -> Iterator[Session]:
    """A transaction whose expected errors become short messages, not tracebacks."""
    try:
        with session_scope() as session:
            yield session
    except AppError as error:
        _fail(error.message)
    except OperationalError:
        _fail("cannot reach PostgreSQL. Run `patchmark doctor`.")
    except ProgrammingError as error:
        if "does not exist" not in str(error):
            raise
        _fail("the database schema is missing or out of date. Run `make migrate`.")


def _fail(message: str) -> None:
    errors.print(f"[red]Error:[/red] {escape(message)}", highlight=False)
    raise typer.Exit(1)


def _find_benchmark(session: Session, prefix: str) -> Benchmark:
    if not re.fullmatch(r"[0-9a-f-]{4,36}", prefix):
        raise InvalidRequestError("give at least the first 4 characters of a benchmark ID")
    matches = session.scalars(
        select(Benchmark).where(cast(Benchmark.id, String).startswith(prefix)).limit(2)
    ).all()
    if not matches:
        raise NotFoundError(f"no benchmark starts with {prefix!r}")
    if len(matches) > 1:
        raise InvalidRequestError(f"several benchmarks start with {prefix!r}; use more characters")
    return matches[0]


@app.command()
def seed() -> None:
    """Add the built-in tasks, providers and mock models. Safe to repeat."""
    from patchmark.services.seed import seed as run_seed

    with _session() as session:
        results = run_seed(session, get_settings())
    for slug, version, created in results:
        console.print(f"{slug} v{version} {'imported' if created else 'unchanged'}")


@app.command()
def doctor() -> None:
    """Check that everything a benchmark needs is available."""
    from patchmark.cli.doctor import Level, run_checks

    styles = {Level.OK: "green", Level.WARNING: "yellow", Level.PROBLEM: "red"}
    findings = run_checks(get_settings())
    for finding in findings:
        label = f"[{styles[finding.level]}]{finding.level:<8}[/]"
        console.print(f"{label} {finding.subject:<11} {finding.message}", highlight=False)
    if any(finding.level is Level.PROBLEM for finding in findings):
        raise typer.Exit(1)


# --- tasks -----------------------------------------------------------------------


@tasks_app.command("list")
def list_tasks(
    archived: Annotated[bool, typer.Option(help="Include archived tasks.")] = False,
) -> None:
    """List benchmark tasks."""
    with _session() as session:
        query = select(BenchmarkTask).order_by(BenchmarkTask.slug)
        if not archived:
            query = query.where(BenchmarkTask.archived_at.is_(None))
        rows = [
            (t.slug, t.versions[0].version, t.difficulty, t.category, t.name)
            for t in session.scalars(query)
        ]
    table(("Task", "Version", "Difficulty", "Category", "Name"), rows)


@tasks_app.command("import")
def import_task(
    path: Annotated[Path, typer.Argument(exists=True, help="Task directory or its task.yaml.")],
) -> None:
    """Import a task, or a new version of one."""
    from patchmark.services.tasks import import_bundle

    with _session() as session:
        version, created = import_bundle(session, path)
        slug = version.task.slug
    console.print(f"{slug} v{version.version} {'imported' if created else 'unchanged'}")


@tasks_app.command("verify")
def verify_tasks(
    paths: Annotated[
        list[Path] | None, typer.Argument(help="Task directories. Default: all built-in tasks.")
    ] = None,
) -> None:
    """Run each task's reference and incorrect patches to prove its tests work."""
    from patchmark.sandbox.base import SandboxInfrastructureError
    from patchmark.sandbox.docker import DockerSandbox
    from patchmark.services.seed import task_directories
    from patchmark.services.verification import verify_bundle

    settings = get_settings()
    sandbox = DockerSandbox(settings)
    failed = False
    for path in paths or task_directories(settings.benchmarks_dir):
        try:
            slug, checks = verify_bundle(sandbox, settings, path)
        except (AppError, SandboxInfrastructureError, ValueError) as error:
            _fail(f"{path}: {error}")
            return
        console.print(f"[bold]{slug}[/bold]")
        for check in checks:
            failed |= not check.passed
            mark = "[green]ok[/green]  " if check.passed else "[red]FAIL[/red]"
            console.print(f"  {mark} {check.name}", highlight=False)
            if not check.passed:
                console.print(f"       {check.detail}", markup=False)
    if failed:
        raise typer.Exit(1)


# --- models and prices -------------------------------------------------------------


@models_app.command("list")
def list_models() -> None:
    """List model configurations."""
    with _session() as session:
        query = select(ModelConfiguration).where(ModelConfiguration.archived_at.is_(None))
        rows = [
            (m.name, m.provider.display_name, m.model, m.max_output_tokens, m.temperature)
            for m in session.scalars(query.order_by(ModelConfiguration.name))
        ]
    table(("Name", "Provider", "Model", "Max output tokens", "Temperature"), rows)


@models_app.command("add")
def add_model(
    name: Annotated[str, typer.Argument(help="Your name for this configuration.")],
    provider: Annotated[str, typer.Option(help="anthropic, openai or mock.")],
    model: Annotated[str, typer.Option(help="The provider's model identifier.")],
    max_output_tokens: Annotated[int | None, typer.Option(min=1)] = None,
    temperature: Annotated[float | None, typer.Option(min=0, max=2)] = None,
    system_prompt_file: Annotated[
        Path | None, typer.Option(exists=True, help="Replaces the default instructions.")
    ] = None,
    setting: Annotated[
        list[str] | None, typer.Option(help="Provider setting, such as effort=high.")
    ] = None,
) -> None:
    """Add a model configuration."""
    from patchmark.services.model_configs import create_model

    pairs = [item.partition("=") for item in setting or []]
    if any(not separator for _, separator, _ in pairs):
        raise typer.BadParameter("settings look like name=value", param_hint="--setting")
    with _session() as session:
        create_model(
            session,
            name=name,
            provider=provider,
            model=model,
            max_output_tokens=max_output_tokens or get_settings().default_max_output_tokens,
            temperature=temperature,
            system_prompt=system_prompt_file.read_text() if system_prompt_file else None,
            provider_settings={key: value for key, _, value in pairs},
        )
    console.print(f"{name} added")


@prices_app.command("list")
def list_prices() -> None:
    """List all prices, newest first. The newest one per model is used."""
    with _session() as session:
        query = select(PricingConfiguration).order_by(PricingConfiguration.effective_from.desc())
        rows = [
            (
                p.provider,
                p.model,
                f"${p.input_per_million:.4f}",
                f"${p.output_per_million:.4f}",
                p.effective_from.strftime("%Y-%m-%d %H:%M UTC"),
                p.source_note,
            )
            for p in session.scalars(query)
        ]
    table(("Provider", "Model", "Input / 1M", "Output / 1M", "From", "Note"), rows)


@prices_app.command("set")
def set_price(
    model: Annotated[str, typer.Argument(help="The provider's model identifier.")],
    provider: Annotated[str, typer.Option(help="anthropic, openai or mock.")],
    input_price: Annotated[float, typer.Option("--input", min=0, help="USD per 1M tokens.")],
    output_price: Annotated[float, typer.Option("--output", min=0, help="USD per 1M tokens.")],
    note: Annotated[str | None, typer.Option(help="Where the price comes from.")] = None,
) -> None:
    """Set the price for future runs. Earlier runs keep their recorded costs."""
    from patchmark.services.model_configs import add_price

    with _session() as session:
        add_price(
            session,
            provider=provider,
            model=model,
            input_per_million=Decimal(str(input_price)),
            output_per_million=Decimal(str(output_price)),
            source_note=note,
        )
    console.print(f"Price set for {model}")


# --- running benchmarks ------------------------------------------------------------


@app.command()
def run(
    task: Annotated[str, typer.Option(help="Task ID, or ID@version.")],
    model: Annotated[list[str], typer.Option(help="Model configuration. Repeat to compare.")],
    runs: Annotated[int, typer.Option(min=1, help="Independent runs per model.")] = 3,
    max_output_tokens: Annotated[int | None, typer.Option(min=1)] = None,
    temperature: Annotated[float | None, typer.Option(min=0, max=2)] = None,
    budget: Annotated[
        float | None, typer.Option(help="Stop before estimated cost can exceed this many USD.")
    ] = None,
    wait: Annotated[bool, typer.Option(help="Wait, then print the report.")] = False,
) -> None:
    """Start a benchmark. A worker must be running to process it."""
    from patchmark.orchestration.dispatch import Dispatcher
    from patchmark.services import benchmarks, model_configs
    from patchmark.services import tasks as task_service
    from patchmark.workers.celery_app import send_run

    slug, _, number = task.partition("@")
    if number and not number.isdigit():
        raise typer.BadParameter("the version must be a number", param_hint="--task")
    with _session() as session:
        benchmark, _ = benchmarks.create_benchmark(
            session,
            get_settings(),
            version=task_service.get_version(session, slug, int(number) if number else None),
            models=[model_configs.get_model(session, name) for name in model],
            runs_per_model=runs,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
            budget_usd=None if budget is None else Decimal(str(budget)),
        )
        run_ids = [item.id for item in benchmark.runs]
    console.print(f"Benchmark [bold]{benchmark.id}[/bold]: {len(run_ids)} runs", highlight=False)
    if Dispatcher(get_session_factory(), send_run).dispatch(run_ids) < len(run_ids):
        errors.print("The queue is unavailable. The runs are saved and will start once it is back.")
    if wait:
        _wait(str(benchmark.id))
        report(str(benchmark.id))
    else:
        console.print(f"Follow it with: patchmark benchmark status {str(benchmark.id)[:8]}")


def _wait(benchmark_id: str) -> None:
    from patchmark.services.system import worker_silence_limit

    # A worker reports within this time, so silence after it means none is running.
    warn_at = time.monotonic() + worker_silence_limit(get_settings()).total_seconds()
    with console.status("Waiting for the worker") as status:
        while True:
            with _session() as session:
                benchmark = _find_benchmark(session, benchmark_id)
            if benchmark.status in FINISHED:
                return
            done = benchmark.completed_run_count + benchmark.failed_run_count
            if benchmark.started_at:
                status.update(f"{done} of {benchmark.expected_run_count} runs finished")
            elif time.monotonic() > warn_at:
                status.update("Nothing has started yet. Is `make worker` running?")
            time.sleep(0.5)


@benchmark_app.command("list")
def list_benchmarks(limit: Annotated[int, typer.Option(min=1, max=200)] = 20) -> None:
    """List recent benchmarks."""
    with _session() as session:
        query = select(Benchmark).order_by(Benchmark.created_at.desc()).limit(limit)
        rows = [
            (
                str(b.id)[:8],
                b.name,
                b.status,
                f"{b.completed_run_count + b.failed_run_count} of {b.expected_run_count}",
                b.created_at.strftime("%Y-%m-%d %H:%M UTC"),
            )
            for b in session.scalars(query)
        ]
    table(("ID", "Name", "Status", "Finished", "Created"), rows)


@benchmark_app.command("status")
def benchmark_status(benchmark_id: BenchmarkId) -> None:
    """Show the progress of a benchmark and each of its runs."""
    from patchmark.services.results import load_runs

    with _session() as session:
        benchmark = _find_benchmark(session, benchmark_id)
        runs = load_runs(session, benchmark.id)
    counts = Counter(run.status for run in runs)
    console.print(f"{benchmark.name} — {benchmark.status}", highlight=False, markup=False)
    console.print(", ".join(f"{count} {status}" for status, count in counts.items()))
    rows = [
        (
            run.model_snapshot["configuration_name"],
            run.run_index,
            run.status,
            run.outcome,
            run.attempt_count,
            run.error_message,
        )
        for run in sorted(runs, key=lambda r: (r.model_snapshot["configuration_name"], r.run_index))
    ]
    table(("Model", "Run", "Status", "Outcome", "Attempts", "Detail"), rows)


@benchmark_app.command("cancel")
def cancel_benchmark(benchmark_id: BenchmarkId) -> None:
    """Cancel a benchmark. Runs in progress stop at the next checkpoint."""
    from patchmark.orchestration.store import RunStore

    with _session() as session:
        found = _find_benchmark(session, benchmark_id)
        store = RunStore(get_session_factory(), get_settings())
        benchmark = store.cancel(session, found.id)
    console.print(f"{benchmark.name}: {benchmark.status}", highlight=False)


@app.command()
def report(
    benchmark_id: BenchmarkId,
    format: Annotated[ReportFormat, typer.Option()] = ReportFormat.TABLE,
) -> None:
    """Compare the models in a benchmark."""
    from patchmark.services.results import load_runs, summarize

    with _session() as session:
        benchmark = _find_benchmark(session, benchmark_id)
        summary = summarize(benchmark, load_runs(session, benchmark.id))
        text = markdown_report(benchmark, summary) if format is ReportFormat.MARKDOWN else None
    if text is None:
        print_report(benchmark, summary)
    else:
        typer.echo(text, nl=False)


@app.command()
def page(
    benchmark_ids: Annotated[list[str], typer.Argument(help="One or more benchmark IDs.")],
    output: Annotated[Path, typer.Option(help="File to write.")] = Path("results.html"),
    title: Annotated[str, typer.Option(help="Heading of the page.")] = "Benchmark results",
) -> None:
    """Write a web page that compares models over one or more benchmarks."""
    from patchmark.reports.page import render_page
    from patchmark.services.results import load_runs

    with _session() as session:
        found = dict.fromkeys(_find_benchmark(session, prefix) for prefix in benchmark_ids)
        html = render_page([(b, load_runs(session, b.id)) for b in found], title)
    output.write_text(html, encoding="utf-8")
    console.print(f"Wrote {output}")


@app.command()
def export(
    benchmark_id: BenchmarkId,
    format: Annotated[ExportFormat, typer.Option()] = ExportFormat.JSON,
    output: Annotated[Path | None, typer.Option(help="File to write. Default: stdout.")] = None,
) -> None:
    """Export every run of a benchmark."""
    from patchmark.services.results import export_csv, export_json

    with _session() as session:
        benchmark = _find_benchmark(session, benchmark_id)
        if format is ExportFormat.CSV:
            text = export_csv(session, benchmark)
        else:
            text = json.dumps(export_json(session, benchmark), indent=2) + "\n"
    if output is None:
        typer.echo(text, nl=False)
    else:
        output.write_text(text)
        console.print(f"Wrote {output}")


if __name__ == "__main__":
    app()
