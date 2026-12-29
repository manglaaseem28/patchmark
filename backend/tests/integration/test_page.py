"""The results page, built from real rows."""

import base64
import hashlib
import re
from uuid import UUID

import pytest
from sqlalchemy import select
from support import HIDDEN_TEST, Harness

from patchmark.core.config import Settings
from patchmark.core.database import SessionFactory
from patchmark.models import BenchmarkRun, GeneratedArtifact
from patchmark.models.enums import ArtifactKind
from patchmark.reports.page import MAX_PATCH_LINES, _inline_code, render_page
from patchmark.services.benchmarks import get_benchmark
from patchmark.services.results import load_runs


@pytest.fixture
def harness(sessions: SessionFactory, settings: Settings) -> Harness:
    return Harness(sessions, settings)


def page(harness: Harness, *benchmark_ids: UUID, title: str = "Results") -> str:
    with harness.sessions() as session:
        found = [get_benchmark(session, benchmark_id) for benchmark_id in benchmark_ids]
        return render_page([(b, load_runs(session, b.id)) for b in found], title)


def squares(html: str, state: str) -> int:
    return len(re.findall(rf'<a class="mark {state}"', html))


def set_patch(harness: Harness, benchmark_id: UUID, content: str) -> None:
    with harness.sessions.begin() as session:
        artifact = session.scalars(
            select(GeneratedArtifact)
            .join(BenchmarkRun, BenchmarkRun.id == GeneratedArtifact.run_id)
            .where(
                BenchmarkRun.benchmark_id == benchmark_id,
                GeneratedArtifact.kind == ArtifactKind.PATCH,
            )
        ).one()
        artifact.content = content


def test_shows_every_run_by_what_it_says_about_the_model(harness: Harness) -> None:
    benchmark_id = harness.create("mock-mixed", "mock-error", "mock-success", runs=2)
    harness.drain()
    html = page(harness, benchmark_id)
    assert [squares(html, s) for s in ("passed", "failed", "excluded", "open")] == [3, 1, 2, 0]
    assert "2 of 2 runs" in html
    # Best first. A provider outage is no result, so that model comes last.
    names = re.findall(r'<div class="name"><strong>(.*?)</strong>', html)
    assert names == ["mock-success", "mock-mixed", "mock-error"]
    assert "These results are simulated." in html
    assert "Simulated: gets every second run wrong" in html


def test_unfinished_benchmark(harness: Harness) -> None:
    html = page(harness, harness.create("mock-success"))
    assert squares(html, "open") == 1
    assert "Not finished" in html


def test_several_benchmarks_are_pooled_per_model(harness: Harness) -> None:
    first = harness.create("mock-success", runs=2)
    second = harness.create("mock-success", "mock-incorrect", runs=1)
    harness.drain()
    html = page(harness, first, second)
    assert "3 of 3 runs" in html
    assert "0 of 1 runs" in html
    assert "not run" in html  # mock-incorrect took no part in the first benchmark.


def test_model_output_cannot_run_code(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success")
    harness.drain()
    attack = '</pre><script>alert(1)</script><img src=x onerror="alert(1)">'
    set_patch(harness, benchmark_id, f"+{attack}")
    with harness.sessions.begin() as session:
        run = session.scalars(select(BenchmarkRun)).one()
        run.error_message = attack
    html = page(harness, benchmark_id, title=attack)
    assert "<img" not in html
    # One script, and the policy allows exactly that one.
    [script] = re.findall(r"<script>(.*?)</script>", html, re.DOTALL)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in html
    assert "default-src 'none'" in html


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("call `run` & `<b>`", "call <code>run</code> &amp; <code>&lt;b&gt;</code>"),
        ("one ` <b>", "one ` &lt;b&gt;"),
        ("<b>", "&lt;b&gt;"),
    ],
)
def test_quoted_words_become_code_and_stay_escaped(text: str, html: str) -> None:
    assert _inline_code(text) == html


def test_hidden_tests_stay_hidden(harness: Harness) -> None:
    benchmark_id = harness.create("mock-incorrect")
    harness.drain()
    html = page(harness, benchmark_id)
    assert HIDDEN_TEST not in html
    assert "test_hidden_marker" not in html


def test_long_patches_are_cut(harness: Harness) -> None:
    benchmark_id = harness.create("mock-success")
    harness.drain()
    set_patch(harness, benchmark_id, "+line\n" * (MAX_PATCH_LINES + 7))
    html = page(harness, benchmark_id)
    assert html.count(">+line<") == MAX_PATCH_LINES
    assert "7 more lines" in html
