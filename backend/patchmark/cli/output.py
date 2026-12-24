"""Terminal and Markdown rendering for the CLI."""

from collections.abc import Sequence

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from patchmark.analytics.metrics import MetricDefinition, MetricValue, metric_definitions
from patchmark.models import Benchmark
from patchmark.services.results import BenchmarkSummary, ModelSummary

console = Console()
errors = Console(stderr=True)

UNKNOWN = "unknown"
CAVEATS = (
    "Passing tests is evidence, not proof, of a correct solution.",
    "Ranges are 95% Wilson confidence intervals. Overlapping ranges mean the runs do "
    "not show which model is better.",
)
SIMULATED_NOTE = "Models marked (simulated) replay stored patches. Their results are not real."


def table(columns: Sequence[str], rows: Sequence[Sequence[object]], title: str = "") -> None:
    output = Table(title=title or None, title_justify="left", header_style="bold")
    for column in columns:
        output.add_column(column, overflow="fold")
    for row in rows:
        output.add_row(*(escape("-" if value is None else str(value)) for value in row))
    console.print(output)


def format_metric(definition: MetricDefinition, metric: MetricValue) -> str:
    if metric.value is None:
        return UNKNOWN if definition.unit == "usd" else "-"
    value = metric.value
    match definition.unit:
        case "ratio":
            text = f"{value:.0%}"
            if metric.low is not None and metric.high is not None:
                text += f" ({metric.low:.0%}–{metric.high:.0%})"
        case "ms":
            text = f"{value / 1000:.2f} s" if value >= 1000 else f"{value:.0f} ms"
        case "usd":
            text = f"${value:.4f}"
        case _:
            text = f"{value:,.0f}"
    return f"{text}, n={metric.sample_size}"


def _heading(model: ModelSummary) -> str:
    return model.configuration_name + (" (simulated)" if model.is_simulated else "")


def _report_rows(summary: BenchmarkSummary) -> list[list[str]]:
    rows = [["Finished runs", *(f"{m.finished_runs} of {m.planned_runs}" for m in summary.models)]]
    rows.append(["Excluded runs", *(str(model.excluded_runs) for model in summary.models)])
    for definition in metric_definitions():
        label = definition.label + (" (estimate)" if definition.estimated else "")
        rows.append(
            [
                label,
                *(format_metric(definition, m.metrics[definition.name]) for m in summary.models),
            ]
        )
    outcomes = [
        ", ".join(f"{outcome} {count}" for outcome, count in model.outcomes.items()) or "-"
        for model in summary.models
    ]
    rows.append(["Outcomes", *outcomes])
    return rows


def _notes(summary: BenchmarkSummary) -> list[str]:
    simulated = any(model.is_simulated for model in summary.models)
    return [*([SIMULATED_NOTE] if simulated else []), *CAVEATS]


def print_report(benchmark: Benchmark, summary: BenchmarkSummary) -> None:
    columns = ["Metric", *(_heading(model) for model in summary.models)]
    table(columns, _report_rows(summary), title=f"{benchmark.name} — {benchmark.status}")
    for note in _notes(summary):
        console.print(f"• {note}", style="dim", highlight=False)


def markdown_report(benchmark: Benchmark, summary: BenchmarkSummary) -> str:
    version = benchmark.task_version
    columns = ["Metric", *(_heading(model) for model in summary.models)]
    lines = [
        f"# {benchmark.name}",
        "",
        f"- Status: {benchmark.status}",
        f"- Task: `{version.task.slug}` version {version.version} (`{version.checksum[:12]}`)",
        f"- Benchmark ID: `{benchmark.id}`",
        "",
        _markdown_row(columns),
        "|" + "---|" * len(columns),
        *(_markdown_row(row) for row in _report_rows(summary)),
        "",
        *(f"- {note}" for note in _notes(summary)),
    ]
    return "\n".join(lines) + "\n"


def _markdown_row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"
