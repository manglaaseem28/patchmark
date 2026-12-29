"""A results page: one HTML file that compares models over one or more benchmarks.

The page shows model output, which is untrusted. Jinja escapes every value, and the
content security policy only allows the script that ships with the template."""

import base64
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from importlib.resources import files

from jinja2 import Environment, PackageLoader, StrictUndefined
from markupsafe import Markup

from patchmark.analytics.metrics import (
    MetricValue,
    RunRecord,
    compute_metrics,
    metric_definitions,
)
from patchmark.models import Benchmark, BenchmarkRun
from patchmark.models.base import utcnow
from patchmark.models.enums import ArtifactKind, Outcome
from patchmark.orchestration.state_machine import MODEL_ATTRIBUTABLE
from patchmark.providers.catalog import simulated_behaviour
from patchmark.reports.formatting import UNKNOWN, format_ms, format_value
from patchmark.services.results import run_record

MAX_PATCH_LINES = 300


class RunState(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    # Ended for a reason that says nothing about the model.
    EXCLUDED = "excluded"
    OPEN = "open"


@dataclass(frozen=True)
class PatchLine:
    kind: str
    text: str


@dataclass(frozen=True)
class RunView:
    anchor: str
    index: int
    state: RunState
    outcome: str
    detail: str | None
    facts: list[tuple[str, str]]
    failed_tests: list[str]
    patch: list[PatchLine]
    hidden_patch_lines: int


@dataclass(frozen=True)
class Cell:
    model: str
    passed: int
    judged: int
    runs: list[RunView]


@dataclass(frozen=True)
class TaskView:
    anchor: str
    name: str
    slug: str
    version: int
    difficulty: str
    problem: Markup
    cells: list[Cell]


@dataclass(frozen=True)
class ModelView:
    name: str
    model: str
    is_simulated: bool
    # What a simulated model is built to do.
    behaviour: str | None
    passed: int
    success: MetricValue
    metrics: list[str]


def render_page(benchmarks: Sequence[tuple[Benchmark, Sequence[BenchmarkRun]]], title: str) -> str:
    models = _models([run for _, runs in benchmarks for run in runs])
    order = [model.name for model in models]
    tasks = [
        _task(number, benchmark, runs, order)
        for number, (benchmark, runs) in enumerate(benchmarks, start=1)
    ]
    environment = Environment(
        loader=PackageLoader("patchmark.reports"),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    script = files("patchmark.reports").joinpath("templates/page.js").read_text()
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return environment.get_template("page.html.j2").render(
        title=title,
        generated=utcnow(),
        models=models,
        tasks=tasks,
        run_count=sum(len(runs) for _, runs in benchmarks),
        metric_definitions=metric_definitions(),
        any_simulated=any(model.is_simulated for model in models),
        all_simulated=all(model.is_simulated for model in models),
        script=Markup(script),  # noqa: S704 - our own file, not model output
        script_hash=f"sha256-{digest}",
    )


def _models(runs: Sequence[BenchmarkRun]) -> list[ModelView]:
    """Each model over all tasks, best first. Models without a result come last."""
    groups: dict[str, list[BenchmarkRun]] = {}
    for run in runs:
        groups.setdefault(run.model_snapshot["configuration_name"], []).append(run)
    views = [_model(name, group) for name, group in groups.items()]
    return sorted(views, key=lambda m: 1.0 if m.success.value is None else -m.success.value)


def _model(name: str, runs: Sequence[BenchmarkRun]) -> ModelView:
    records: list[RunRecord] = [run_record(run) for run in runs if run.outcome is not None]
    metrics = compute_metrics(records)
    return ModelView(
        name=name,
        model=runs[0].model_snapshot["model"],
        is_simulated=runs[0].model_snapshot["is_simulated"],
        behaviour=simulated_behaviour(
            runs[0].model_snapshot["provider"], runs[0].model_snapshot["model"]
        ),
        passed=sum(record.passed for record in records),
        success=metrics["success_rate"],
        metrics=[format_value(d, metrics[d.name]) for d in metric_definitions()],
    )


def _task(
    number: int, benchmark: Benchmark, runs: Sequence[BenchmarkRun], order: Sequence[str]
) -> TaskView:
    version = benchmark.task_version
    cells = []
    for name in order:
        group = [run for run in runs if run.model_snapshot["configuration_name"] == name]
        cells.append(
            Cell(
                model=name,
                passed=sum(run.outcome is Outcome.PASSED for run in group),
                judged=sum(run.outcome in MODEL_ATTRIBUTABLE for run in group),
                runs=[_run(run) for run in group],
            )
        )
    return TaskView(
        anchor=f"task-{number}",
        name=version.task.name,
        slug=version.task.slug,
        version=version.version,
        difficulty=version.task.difficulty,
        problem=_inline_code(version.problem_statement),
        cells=cells,
    )


def _inline_code(text: str) -> Markup:
    """Show `quoted` words as code. Everything is escaped."""
    parts = text.split("`")
    if len(parts) % 2 == 0:
        return Markup.escape(text)  # A backtick without a partner.
    return Markup().join(
        Markup("<code>{}</code>").format(part) if index % 2 else part
        for index, part in enumerate(parts)
    )


def _run(run: BenchmarkRun) -> RunView:
    patch = next((a.content for a in run.artifacts if a.kind is ArtifactKind.PATCH), "")
    lines = patch.splitlines()
    return RunView(
        anchor=f"run-{run.id}",
        index=run.run_index,
        state=_state(run.outcome),
        outcome=(run.outcome or run.status).replace("_", " "),
        detail=run.error_message,
        facts=_facts(run),
        failed_tests=_failed_tests(run),
        patch=[PatchLine(_line_kind(line), line) for line in lines[:MAX_PATCH_LINES]],
        hidden_patch_lines=max(0, len(lines) - MAX_PATCH_LINES),
    )


def _state(outcome: Outcome | None) -> RunState:
    if outcome is None:
        return RunState.OPEN
    if outcome is Outcome.PASSED:
        return RunState.PASSED
    return RunState.FAILED if outcome in MODEL_ATTRIBUTABLE else RunState.EXCLUDED


def _facts(run: BenchmarkRun) -> list[tuple[str, str]]:
    if run.outcome is None:
        return []
    record = run_record(run)
    facts = []
    if run.evaluation and run.evaluation.tests_total is not None:
        facts.append(("Tests", f"{run.evaluation.tests_passed} of {run.evaluation.tests_total}"))
    if record.latency_ms is not None:
        facts.append(("Latency", format_ms(record.latency_ms)))
    facts.append(("Tokens", UNKNOWN if record.total_tokens is None else f"{record.total_tokens:,}"))
    facts.append(("Cost", UNKNOWN if record.cost_usd is None else f"${record.cost_usd:.4f}"))
    facts.append(("Requests", str(run.attempt_count)))
    return facts


def _failed_tests(run: BenchmarkRun) -> list[str]:
    """Names only. Failure messages can quote the hidden tests."""
    if run.evaluation is None:
        return []
    report = run.evaluation.report
    suites = (
        (report.get("functional") or {}).get("target"),
        (report.get("regression") or {}).get("existing"),
    )
    return [
        test["name"].rpartition("::")[2]
        for suite in suites
        if suite
        for test in suite["tests"]
        if test["outcome"] not in ("passed", "skipped")
    ]


def _line_kind(line: str) -> str:
    if line.startswith(("diff ", "--- ", "+++ ")):
        return "meta"
    return {"+": "add", "-": "del", "@": "hunk"}.get(line[:1], "same")
