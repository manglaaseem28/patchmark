"""The command line against a real database, with a fake queue and sandbox."""

import csv
import io
import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml
from click.testing import Result
from sqlalchemy import Engine
from support import HIDDEN_TEST, Harness
from typer.testing import CliRunner

from patchmark.cli.main import app
from patchmark.cli.output import console, errors
from patchmark.core import database
from patchmark.core.config import Settings, get_settings
from patchmark.core.database import SessionFactory, build_session_factory
from patchmark.core.errors import InvalidRequestError
from patchmark.models.enums import BenchmarkStatus
from patchmark.services.model_configs import create_model
from patchmark.workers import celery_app

Cli = Callable[..., Result]


@pytest.fixture
def harness(sessions: SessionFactory, settings: Settings) -> Harness:
    return Harness(sessions, settings)


@pytest.fixture
def cli(harness: Harness, engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Cli:
    factory = build_session_factory(engine)
    monkeypatch.setattr(database, "get_session_factory", lambda: factory)
    monkeypatch.setattr("patchmark.cli.main.get_session_factory", lambda: factory)
    monkeypatch.setattr(celery_app, "send_run", harness._send)
    # Rich reads COLUMNS once, on import, so setting it here would be too late.
    for stream in (console, errors):
        monkeypatch.setattr(stream, "width", 200)

    def invoke(*args: str, code: int = 0) -> Result:
        result = CliRunner().invoke(app, list(args))
        assert result.exit_code == code, result.output
        return result

    return invoke


def start(cli: Cli, harness: Harness, *args: str) -> str:
    output = cli("run", "--task", "set-x", *args).output
    match = re.search(r"[0-9a-f-]{36}", output)
    assert match
    harness.drain()
    return match.group()


def test_run_status_report_and_export(cli: Cli, harness: Harness) -> None:
    # Names are deliberately not alphabetical: reports keep the order given.
    models = ["--model", "mock-success", "--model", "mock-mixed", "--model", "mock-error"]
    benchmark_id = start(cli, harness, *models, "--runs", "2")

    status = cli("benchmark", "status", benchmark_id[:8]).output
    assert "completed" in status
    assert "provider_server_error" in status
    assert benchmark_id[:8] in cli("benchmark", "list").output

    report = cli("report", benchmark_id, "--format", "markdown").output
    assert re.search(r"mock-success.*mock-mixed.*mock-error", report)
    assert "| Success rate | 100% (34%–100%), n=2 | 50% (9%–91%), n=2 | - |" in report
    assert "| Excluded runs | 0 | 0 | 2 |" in report
    assert "not real" in report

    exported = json.loads(cli("export", benchmark_id).output)
    assert len(exported["runs"]) == 6
    assert exported["task"]["id"] == "set-x"
    assert "+x = 2" in exported["runs"][0]["patch"]
    assert HIDDEN_TEST not in json.dumps(exported)
    assert "mock_patches" not in json.dumps(exported)

    rows = list(csv.DictReader(io.StringIO(cli("export", benchmark_id, "--format", "csv").output)))
    assert [row["outcome"] for row in rows].count("passed") == 3


def test_export_to_a_file(cli: Cli, harness: Harness, tmp_path: Path) -> None:
    benchmark_id = start(cli, harness, "--model", "mock-success", "--runs", "1")
    target = tmp_path / "out.json"
    cli("export", benchmark_id, "--output", str(target))
    assert json.loads(target.read_text())["benchmark"]["id"] == benchmark_id


def test_page_is_written_once_per_benchmark(cli: Cli, harness: Harness, tmp_path: Path) -> None:
    benchmark_id = start(cli, harness, "--model", "mock-success", "--runs", "2")
    target = tmp_path / "results.html"
    cli("page", benchmark_id, benchmark_id[:8], "--output", str(target), "--title", "My models")
    html = target.read_text()
    assert "<h1>My models</h1>" in html
    assert "2 independent runs" in html


def test_prices_make_costs_known(cli: Cli, harness: Harness) -> None:
    cli("prices", "set", "mock-success", "--provider", "mock", "--input", "1", "--output", "5")
    assert "$5.0000" in cli("prices", "list").output
    benchmark_id = start(cli, harness, "--model", "mock-success", "--runs", "1", "--budget", "1")
    assert re.search(r"Cost per run \(estimate\) \| \$0\.\d+", report(cli, benchmark_id))


def report(cli: Cli, benchmark_id: str) -> str:
    return cli("report", benchmark_id, "--format", "markdown").output


def test_cancel(cli: Cli, harness: Harness) -> None:
    output = cli("run", "--task", "set-x", "--model", "mock-success").output
    benchmark_id = output.split()[1].rstrip(":")
    assert "cancelled" in cli("benchmark", "cancel", benchmark_id).output
    harness.drain()
    assert harness.sandbox.calls == []


def test_queue_outage_is_reported_and_recoverable(cli: Cli, harness: Harness) -> None:
    harness.queue_down = True
    result = cli("run", "--task", "set-x", "--model", "mock-success", "--runs", "1")
    assert "queue is unavailable" in result.output
    assert harness.store.undispatched_runs()


def test_seed_is_repeatable_and_imports_every_builtin_task(cli: Cli) -> None:
    first, second = cli("seed").output, cli("seed").output
    assert first.count("imported") == 5
    assert second.count("unchanged") == 5
    assert "inventory-reservation" in cli("tasks", "list").output


def test_changed_task_needs_a_new_version(cli: Cli, tmp_path: Path) -> None:
    import shutil

    bundle = tmp_path / "task"
    shutil.copytree(get_settings().benchmarks_dir / "pagination", bundle)
    cli("tasks", "import", str(bundle))
    manifest = yaml.safe_load((bundle / "task.yaml").read_text())
    manifest["problem_statement"] = "Something easier"
    (bundle / "task.yaml").write_text(yaml.safe_dump(manifest))
    assert "set the version to 2" in cli("tasks", "import", str(bundle), code=1).output
    (bundle / "task.yaml").write_text(yaml.safe_dump({**manifest, "version": 2}))
    assert "v2 imported" in cli("tasks", "import", str(bundle)).output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["run", "--task", "nope", "--model", "mock-success"], "'nope' does not exist"),
        (["run", "--task", "set-x@7", "--model", "mock-success"], "no version 7"),
        (["run", "--task", "set-x", "--model", "nope"], "does not exist"),
        (["run", "--task", "set-x", "--model", "mock-success", "--budget", "1"], "needs a price"),
        (["run", "--task", "set-x", "--model", "mock-success", "--budget", "0"], "more than zero"),
        (["report", "zzzz"], "first 4 characters"),
        (["report", "ffffffff"], "no benchmark starts with"),
        (
            ["models", "add", "m", "--provider", "anthropic", "--model", "x", "--temperature", "1"],
            "does not accept a temperature",
        ),
    ],
)
def test_mistakes_get_a_short_message(cli: Cli, args: list[str], message: str) -> None:
    result = cli(*args, code=1)
    assert message in result.output
    assert "Traceback" not in result.output


def test_adding_a_model_before_seeding_says_what_to_do(sessions: SessionFactory) -> None:
    with sessions.begin() as session, pytest.raises(InvalidRequestError, match="make seed"):
        create_model(session, name="m", provider="openai", model="x", max_output_tokens=1)


def test_add_model(cli: Cli, harness: Harness) -> None:
    options = ["--provider", "anthropic", "--model", "some-model", "--setting", "effort=high"]
    cli("models", "add", "claude-high", *options)
    assert "claude-high" in cli("models", "list").output
    assert "already exists" in cli("models", "add", "claude-high", *options, code=1).output


def test_waiting_ends_when_the_benchmark_does(cli: Cli, harness: Harness) -> None:
    harness.queue_down = True  # Cancel before anything runs, so nothing is left to wait for.
    benchmark_id = harness.create("mock-success")
    cli("benchmark", "cancel", str(benchmark_id))
    from patchmark.cli.main import _wait

    _wait(str(benchmark_id))
    assert harness.benchmark(benchmark_id).status is BenchmarkStatus.CANCELLED
