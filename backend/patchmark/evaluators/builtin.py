"""Built-in evaluators and the outcome decision."""

from pydantic import BaseModel

from patchmark.evaluators.base import EvaluationContext, evaluator
from patchmark.models.enums import Outcome
from patchmark.sandbox.base import SandboxStatus, SuiteResult, TestCase


class PatchReport(BaseModel):
    valid: bool
    applied: bool
    error: str | None
    files_modified: list[str]
    lines_added: int
    lines_removed: int
    hunk_headers_repaired: bool


class SuiteReport(BaseModel):
    total: int
    passed: int
    failed: int
    errors: int
    skipped: int
    exit_code: int
    timed_out: bool
    duration_ms: int
    tests: list[TestCase]

    @property
    def successful(self) -> bool:
        # Zero passing tests is never a success, whatever the exit code says.
        return self.exit_code == 0 and self.passed > 0 and self.failed == self.errors == 0


class FunctionalReport(BaseModel):
    target: SuiteReport | None


class RegressionReport(BaseModel):
    covered: bool  # False when the task defines no regression suite.
    existing: SuiteReport | None
    regression_detected: bool | None


class ResourceReport(BaseModel):
    generation_latency_ms: int | None
    sandbox_duration_ms: int | None
    total_duration_ms: int | None
    timed_out: bool
    memory_limit_exceeded: bool


@evaluator("patch")
def evaluate_patch(context: EvaluationContext) -> PatchReport:
    patch, sandbox = context.patch, context.sandbox
    error = context.patch_error or (sandbox.patch_error if sandbox else None)
    return PatchReport(
        valid=patch is not None and context.patch_error is None,
        applied=bool(sandbox and sandbox.suites),
        error=error,
        files_modified=[file.path for file in patch.files] if patch else [],
        lines_added=patch.lines_added if patch else 0,
        lines_removed=patch.lines_removed if patch else 0,
        hunk_headers_repaired=bool(patch and patch.headers_repaired),
    )


@evaluator("functional")
def evaluate_functional(context: EvaluationContext) -> FunctionalReport:
    return FunctionalReport(target=_suite_report(context.suite("target")))


@evaluator("regression")
def evaluate_regression(context: EvaluationContext) -> RegressionReport:
    report = _suite_report(context.suite("regression"))
    return RegressionReport(
        covered=context.has_regression_suite,
        existing=report,
        regression_detected=None if report is None else not report.successful,
    )


@evaluator("resources")
def evaluate_resources(context: EvaluationContext) -> ResourceReport:
    sandbox = context.sandbox
    return ResourceReport(
        generation_latency_ms=context.generation_latency_ms,
        sandbox_duration_ms=sandbox.duration_ms if sandbox else None,
        total_duration_ms=context.total_duration_ms,
        timed_out=bool(sandbox and _timed_out(context)),
        memory_limit_exceeded=bool(sandbox and sandbox.oom_killed),
    )


def determine_outcome(context: EvaluationContext) -> tuple[Outcome, str | None]:
    """The verdict for a sandbox execution, most specific cause first."""
    sandbox = context.sandbox
    assert sandbox is not None
    if sandbox.patch_error:
        return Outcome.PATCH_APPLY_FAILED, sandbox.patch_error
    if sandbox.oom_killed:
        return Outcome.RESOURCE_LIMIT, "memory limit exceeded"
    if _timed_out(context):
        return Outcome.EVALUATION_TIMEOUT, "tests did not finish in time"
    target = evaluate_functional(context).target
    if target is None or target.total == 0:
        return Outcome.NO_TESTS, "no test results were produced"
    if not target.successful:
        return Outcome.TESTS_FAILED, f"{target.failed + target.errors} of {target.total} failed"
    if evaluate_regression(context).regression_detected:
        return Outcome.REGRESSION, "tests that passed before the change now fail"
    return Outcome.PASSED, None


def _timed_out(context: EvaluationContext) -> bool:
    assert context.sandbox is not None
    return context.sandbox.status is SandboxStatus.TIMED_OUT or any(
        suite.timed_out for suite in context.sandbox.suites
    )


def _suite_report(suite: SuiteResult | None) -> SuiteReport | None:
    if suite is None:
        return None
    tests = suite.tests or []
    counts = {
        outcome: sum(test.outcome == outcome for test in tests)
        for outcome in ("passed", "failed", "error", "skipped")
    }
    return SuiteReport(
        total=len(tests),
        passed=counts["passed"],
        failed=counts["failed"],
        errors=counts["error"],
        skipped=counts["skipped"],
        exit_code=suite.exit_code,
        timed_out=suite.timed_out,
        duration_ms=suite.duration_ms,
        tests=tests,
    )
