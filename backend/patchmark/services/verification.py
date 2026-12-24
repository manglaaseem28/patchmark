"""Checks that a task measures what it claims to, by running it in the sandbox."""

from dataclasses import dataclass
from pathlib import Path

from patchmark.core.config import Settings
from patchmark.evaluators import EvaluationContext, determine_outcome
from patchmark.evaluators.builtin import evaluate_regression
from patchmark.models.enums import Outcome
from patchmark.orchestration.executor import suites_for
from patchmark.patches.diff import PatchPolicy, check_policy, parse_patch
from patchmark.sandbox.base import Sandbox, SandboxRequest
from patchmark.schemas.manifest import TaskVersionContent
from patchmark.services.tasks import load_bundle


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def verify_bundle(sandbox: Sandbox, settings: Settings, path: Path) -> tuple[str, list[Check]]:
    """Returns the task ID and the result of each check:
    the unchanged code fails the target tests but passes the regression tests, the
    reference patch passes everything, and the incorrect patch does not."""
    manifest, content = load_bundle(path)
    baseline = _run(sandbox, settings, content, None)
    outcome, detail = determine_outcome(baseline)
    checks = [
        Check(
            "unchanged code fails the target tests",
            outcome is Outcome.TESTS_FAILED,
            detail or outcome,
        )
    ]
    if content.evaluation.regression_command:
        regressed = evaluate_regression(baseline).regression_detected
        checks.append(
            Check(
                "unchanged code passes the regression tests",
                regressed is False,
                "regression tests failed" if regressed else "",
            )
        )
    for name, label, should_pass in (
        ("success", "reference patch passes", True),
        ("incorrect", "incorrect patch is caught", False),
    ):
        patch = content.mock_patches.get(name)
        if patch is None:
            checks.append(Check(label, False, f"mock/{name}.patch is missing"))
            continue
        outcome, detail = determine_outcome(_run(sandbox, settings, content, patch))
        expected = outcome is Outcome.PASSED if should_pass else outcome in _CAUGHT
        checks.append(Check(label, expected, detail or outcome))
    return manifest.id, checks


# The incorrect patch must fail because of the tests, not because it is unusable.
_CAUGHT = frozenset({Outcome.TESTS_FAILED, Outcome.REGRESSION})


def _run(
    sandbox: Sandbox, settings: Settings, content: TaskVersionContent, patch_text: str | None
) -> EvaluationContext:
    patch = None
    if patch_text is not None:
        patch = parse_patch(patch_text)
        policy = PatchPolicy(
            allowed_paths=content.allowed_paths,
            protected_paths=frozenset(content.evaluation_files),
            max_bytes=settings.max_patch_bytes,
            max_files=settings.max_patch_files,
        )
        check_policy(patch, patch.serialize(), policy)
    result = sandbox.run(
        SandboxRequest(
            environment=content.environment,
            source_files=content.source_files,
            protected_files=content.evaluation_files,
            patch=patch.serialize() if patch else None,
            suites=suites_for(content),
            cpu_limit=content.resources.cpu_limit,
            memory_mb=content.resources.memory_mb,
            label="verify",
        ),
        should_cancel=lambda: False,
    )
    return EvaluationContext(
        has_regression_suite=content.evaluation.regression_command is not None,
        patch=patch,
        sandbox=result,
    )
