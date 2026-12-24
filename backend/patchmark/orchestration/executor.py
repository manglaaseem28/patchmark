"""Executes one run: generate, validate, evaluate.

Safe to call any number of times for the same run. Whoever wins the claim does the
work; everyone else returns immediately.
"""

import logging
import time
from typing import Any
from uuid import UUID

from sqlalchemy.exc import DBAPIError

from patchmark.core.config import Settings
from patchmark.core.logging import log_context
from patchmark.evaluators import EvaluationContext, determine_outcome, evaluate
from patchmark.models.base import utcnow
from patchmark.models.enums import Outcome, RunStatus
from patchmark.orchestration.dispatch import Dispatcher
from patchmark.orchestration.retry import backoff_seconds
from patchmark.orchestration.store import (
    BudgetExceededError,
    Claim,
    LeaseLostError,
    RunStore,
)
from patchmark.patches.diff import (
    Patch,
    PatchMalformedError,
    PatchPolicy,
    PatchRejectedError,
    check_policy,
    extract_diff,
    parse_patch,
)
from patchmark.providers.base import GenerationRequest, GenerationResult, ProviderFailure
from patchmark.providers.registry import MissingCredentialError, ProviderRegistry, RunContext
from patchmark.sandbox.base import (
    Sandbox,
    SandboxInfrastructureError,
    SandboxRequest,
    SandboxResult,
    SandboxStatus,
    SuiteSpec,
)
from patchmark.schemas.manifest import TaskDefinition

logger = logging.getLogger(__name__)

_CANCEL_POLL_SECONDS = 1.0


class RunExecutor:
    def __init__(
        self,
        store: RunStore,
        providers: ProviderRegistry,
        sandbox: Sandbox,
        dispatcher: Dispatcher,
        settings: Settings,
    ) -> None:
        self._store = store
        self._providers = providers
        self._sandbox = sandbox
        self._dispatcher = dispatcher
        self._settings = settings

    def execute(self, run_id: UUID) -> None:
        claim = self._store.claim(run_id)
        if claim is None:
            logger.info("nothing to do for run", extra={"run_id": run_id})
            return
        with log_context(
            correlation_id=claim.correlation_id,
            benchmark_id=claim.benchmark_id,
            run_id=run_id,
            provider=claim.model.provider,
            model=claim.model.model,
        ):
            try:
                self._run(claim)
            except LeaseLostError:
                logger.warning("lease lost, result discarded")
            except DBAPIError:
                # Nothing can be recorded. The lease expires and the run is recovered.
                logger.exception("run interrupted", extra={"failure": "database_failure"})
                raise
            except Exception as error:
                logger.exception("run failed unexpectedly")
                self._fail_unexpected(claim, error)

    def _run(self, claim: Claim) -> None:
        if self._stop_if_cancelled(claim):
            return
        if claim.saved_response is None:
            response = self._generate(claim)
            if response is None or self._stop_if_cancelled(claim):
                return
        else:
            logger.info("resuming with the saved response")
            response = claim.saved_response
            self._store.advance(claim, RunStatus.VALIDATING_PATCH, lease_for=0)
        patch = self._validate(claim, response)
        if patch is not None:
            self._evaluate(claim, patch)

    # --- generation -----------------------------------------------------------

    def _generate(self, claim: Claim) -> str | None:
        """Make one provider request. Returns None if the run ended or will retry."""
        model = claim.model
        try:
            attempt = self._store.begin_attempt(claim)
        except BudgetExceededError as error:
            self._store.finish(claim, Outcome.BUDGET_EXCEEDED, str(error))
            return None
        with log_context(attempt=attempt.number):
            started = time.monotonic()
            try:
                provider = self._providers.build(
                    model.provider,
                    RunContext(claim.run_index, attempt.number, claim.task_version.mock_patches),
                )
            except MissingCredentialError as error:
                failure = ProviderFailure(Outcome.PROVIDER_AUTH, str(error), retryable=False)
                result = GenerationResult(model=model.model, latency_ms=0, error=failure)
            else:
                result = provider.generate(
                    GenerationRequest(
                        model=model.model,
                        system=model.system_prompt,
                        prompt=claim.prompt,
                        max_output_tokens=model.max_output_tokens,
                        timeout_seconds=model.timeout_seconds,
                        temperature=model.temperature,
                        settings=model.provider_settings,
                    )
                )
            self._store.record_attempt(claim, attempt, result)
            logger.info(
                "provider request finished",
                extra={
                    "duration_ms": round((time.monotonic() - started) * 1000),
                    "failure": result.error.category if result.error else None,
                },
            )
            if result.error is None:
                return result.text
            self._handle_failure(claim, result.error, attempt.number)
            return None

    def _handle_failure(self, claim: Claim, failure: ProviderFailure, attempts: int) -> None:
        if failure.retryable and attempts < self._settings.max_provider_attempts:
            self._retry(claim, attempts, minimum=failure.retry_after_seconds)
        else:
            self._store.finish(claim, failure.category, failure.message)

    # --- validation -----------------------------------------------------------

    def _validate(self, claim: Claim, response: str) -> Patch | None:
        definition = TaskDefinition.model_validate(claim.task_version.definition)
        patch: Patch | None = None
        try:
            diff = extract_diff(response)
            if diff is None:
                raise _MissingPatchError("the response contains no diff")
            patch = parse_patch(diff)
            canonical = patch.serialize()
            policy = PatchPolicy(
                allowed_paths=definition.allowed_paths,
                protected_paths=frozenset(claim.task_version.evaluation_files),
                max_bytes=self._settings.max_patch_bytes,
                max_files=self._settings.max_patch_files,
            )
            check_policy(patch, canonical, policy)
        except (_MissingPatchError, PatchMalformedError, PatchRejectedError) as error:
            outcome = _PATCH_OUTCOMES[type(error)]
            context = self._context(claim, definition, patch=patch, patch_error=str(error))
            self._store.finish(claim, outcome, str(error), _evaluation_row(context))
            return None
        self._store.save_patch(claim, canonical)
        return patch

    # --- evaluation -----------------------------------------------------------

    def _evaluate(self, claim: Claim, patch: Patch) -> None:
        version = claim.task_version
        definition = TaskDefinition.model_validate(version.definition)
        suites = suites_for(definition)
        self._store.advance(
            claim,
            RunStatus.EVALUATING,
            lease_for=sum(suite.timeout_seconds for suite in suites)
            + self._settings.sandbox_startup_grace_seconds,
        )
        request = SandboxRequest(
            environment=definition.environment,
            source_files=version.source_files,
            protected_files=version.evaluation_files,
            patch=patch.serialize(),
            suites=suites,
            cpu_limit=definition.resources.cpu_limit,
            memory_mb=definition.resources.memory_mb,
            label=str(claim.run_id),
        )
        try:
            result = self._sandbox.run(request, _CancelCheck(self._store, claim.benchmark_id))
        except SandboxInfrastructureError as error:
            logger.warning("sandbox failed", extra={"error": str(error)})
            failures = self._store.sandbox_failures(claim) + 1
            if failures < self._settings.max_sandbox_attempts:
                self._retry(claim, failures, sandbox_failure=True)
            else:
                self._store.finish(claim, Outcome.SANDBOX_INFRASTRUCTURE, str(error))
            return
        if result.status is SandboxStatus.CANCELLED:
            self._store.finish(claim, Outcome.CANCELLED, "benchmark cancelled")
            return
        context = self._context(claim, definition, patch=patch, sandbox=result)
        outcome, message = determine_outcome(context)
        self._store.finish(claim, outcome, message, _evaluation_row(context), _log_text(result))
        logger.info("run finished", extra={"outcome": outcome, "duration_ms": result.duration_ms})

    # --- helpers ----------------------------------------------------------------

    def _context(
        self, claim: Claim, definition: TaskDefinition, **kwargs: Any
    ) -> EvaluationContext:
        return EvaluationContext(
            has_regression_suite=definition.evaluation.regression_command is not None,
            total_duration_ms=round((utcnow() - claim.started_at).total_seconds() * 1000),
            **kwargs,
        )

    def _retry(
        self,
        claim: Claim,
        failures: int,
        *,
        minimum: float | None = None,
        sandbox_failure: bool = False,
    ) -> None:
        delay = backoff_seconds(
            failures,
            base=self._settings.retry_base_seconds,
            maximum=self._settings.retry_max_seconds,
            minimum=minimum,
        )
        self._store.release_for_retry(claim, delay, sandbox_failure=sandbox_failure)
        logger.info("run will retry", extra={"delay_seconds": round(delay, 2)})
        # Slightly late, so the message never arrives before the run is due.
        self._dispatcher.dispatch([claim.run_id], delay + 0.1)

    def _stop_if_cancelled(self, claim: Claim) -> bool:
        if not self._store.is_cancelled(claim.benchmark_id):
            return False
        self._store.finish(claim, Outcome.CANCELLED, "benchmark cancelled")
        return True

    def _fail_unexpected(self, claim: Claim, error: Exception) -> None:
        try:
            self._store.finish(claim, Outcome.INTERNAL_ERROR, type(error).__name__)
        except LeaseLostError:
            logger.warning("lease lost, result discarded")


class _MissingPatchError(ValueError):
    pass


_PATCH_OUTCOMES: dict[type[Exception], Outcome] = {
    _MissingPatchError: Outcome.PATCH_MISSING,
    PatchMalformedError: Outcome.PATCH_MALFORMED,
    PatchRejectedError: Outcome.PATCH_REJECTED,
}


class _CancelCheck:
    """Asks the database at most once a second whether to stop."""

    def __init__(self, store: RunStore, benchmark_id: UUID) -> None:
        self._store = store
        self._benchmark_id = benchmark_id
        self._next_check = 0.0

    def __call__(self) -> bool:
        if time.monotonic() < self._next_check:
            return False
        self._next_check = time.monotonic() + _CANCEL_POLL_SECONDS
        return self._store.is_cancelled(self._benchmark_id)


def suites_for(definition: TaskDefinition) -> list[SuiteSpec]:
    config = definition.evaluation
    suites = [
        SuiteSpec(name="target", command=config.command, timeout_seconds=config.timeout_seconds)
    ]
    if config.regression_command:
        suites.append(
            SuiteSpec(
                name="regression",
                command=config.regression_command,
                timeout_seconds=config.timeout_seconds,
            )
        )
    return suites


def _evaluation_row(context: EvaluationContext) -> dict[str, Any]:
    report: dict[str, Any] = evaluate(context)
    target = report["functional"]["target"] or {}
    sandbox = context.sandbox
    return {
        "patch_applied": report["patch"]["applied"],
        "tests_total": target.get("total"),
        "tests_passed": target.get("passed"),
        "regression_detected": report["regression"]["regression_detected"],
        "sandbox_duration_ms": sandbox.duration_ms if sandbox else None,
        "sandbox_image": sandbox.image if sandbox else None,
        "sandbox_image_id": sandbox.image_id if sandbox else None,
        "report": report,
    }


def _log_text(result: SandboxResult) -> str:
    return "\n".join(f"=== {suite.name} ===\n{suite.output}" for suite in result.suites)
