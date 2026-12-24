from typing import Any, Literal

import pytest

from patchmark.evaluators import EvaluationContext, determine_outcome, evaluate
from patchmark.models.enums import Outcome
from patchmark.patches.diff import parse_patch
from patchmark.sandbox.base import SandboxResult, SandboxStatus, SuiteResult, TestCase

PATCH = parse_patch("--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1,2 @@\n-a\n+b\n+c\n")
CaseOutcome = Literal["passed", "failed", "error", "skipped"]


def suite(name: Literal["target", "regression"], *outcomes: CaseOutcome, **kw: Any) -> SuiteResult:
    failed = any(o in ("failed", "error") for o in outcomes)
    tests = [TestCase(name=str(i), outcome=o, duration_ms=1) for i, o in enumerate(outcomes)]
    defaults: dict[str, Any] = {
        "exit_code": int(failed),
        "timed_out": False,
        "duration_ms": 5,
        "output": "",
        "output_truncated": False,
        "tests": tests,
    }
    return SuiteResult(name=name, **{**defaults, **kw})


def context(*suites: SuiteResult, **kw: Any) -> EvaluationContext:
    result = SandboxResult(
        status=kw.pop("status", SandboxStatus.FINISHED),
        duration_ms=10,
        image="img",
        image_id="sha256:1",
        suites=list(suites),
        **kw,
    )
    return EvaluationContext(has_regression_suite=True, patch=PATCH, sandbox=result)


@pytest.mark.parametrize(
    ("ctx", "expected"),
    [
        (context(suite("target", "passed"), suite("regression", "passed")), Outcome.PASSED),
        (context(suite("target", "passed", "failed")), Outcome.TESTS_FAILED),
        (context(suite("target", "error")), Outcome.TESTS_FAILED),
        (context(suite("target", "passed"), suite("regression", "failed")), Outcome.REGRESSION),
        (context(suite("target", exit_code=5)), Outcome.NO_TESTS),
        (context(suite("target", tests=None)), Outcome.NO_TESTS),
        (context(status=SandboxStatus.CRASHED), Outcome.NO_TESTS),
        # Skipping every test, or exiting non-zero after passing them, is not a pass.
        (context(suite("target", "skipped")), Outcome.TESTS_FAILED),
        (context(suite("target", "passed", exit_code=1)), Outcome.TESTS_FAILED),
        (context(suite("target", timed_out=True, tests=None)), Outcome.EVALUATION_TIMEOUT),
        (context(status=SandboxStatus.TIMED_OUT), Outcome.EVALUATION_TIMEOUT),
        (context(suite("target", "failed"), oom_killed=True), Outcome.RESOURCE_LIMIT),
        (context(patch_error="does not apply"), Outcome.PATCH_APPLY_FAILED),
    ],
)
def test_outcome(ctx: EvaluationContext, expected: Outcome) -> None:
    assert determine_outcome(ctx)[0] is expected


def test_report_sections() -> None:
    report: Any = evaluate(context(suite("target", "passed", "failed", "skipped")))
    assert report["patch"]["files_modified"] == ["src/a.py"]
    assert (report["patch"]["lines_added"], report["patch"]["lines_removed"]) == (2, 1)
    target = report["functional"]["target"]
    assert (target["total"], target["passed"], target["failed"], target["skipped"]) == (3, 1, 1, 1)
    # The regression suite did not run, so there is no claim either way.
    assert report["regression"]["regression_detected"] is None
