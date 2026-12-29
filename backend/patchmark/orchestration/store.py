"""Every state change of a run goes through this class.

Locking rules, which keep workers, cancellation and recovery free of deadlocks:
- Lock the benchmark row before any of its runs.
- A worker may only write to a run while it holds the run's claim token.
"""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from patchmark.core.config import Settings
from patchmark.core.database import SessionFactory
from patchmark.models import (
    Benchmark,
    BenchmarkRun,
    BenchmarkTaskVersion,
    EvaluationResult,
    GeneratedArtifact,
    ModelAttempt,
    PricingConfiguration,
)
from patchmark.models.base import utcnow
from patchmark.models.enums import (
    ArtifactKind,
    AttemptStatus,
    BenchmarkStatus,
    Outcome,
    RunStatus,
)
from patchmark.orchestration.pricing import current_price, token_cost, worst_case_cost
from patchmark.orchestration.state_machine import (
    ACTIVE,
    TERMINAL,
    check_transition,
    status_for,
)
from patchmark.providers.base import GenerationResult
from patchmark.schemas.model_snapshot import ModelSnapshot

logger = logging.getLogger(__name__)


class LeaseLostError(Exception):
    """Another worker or the reconciler took this run over. Discard local work."""


class BudgetExceededError(Exception):
    pass


@dataclass(frozen=True)
class Claim:
    run_id: UUID
    token: UUID
    benchmark_id: UUID
    correlation_id: UUID
    run_index: int
    model: ModelSnapshot
    prompt: str
    task_version: BenchmarkTaskVersion
    started_at: datetime
    # Present when an earlier worker got a response but did not finish.
    saved_response: str | None


@dataclass(frozen=True)
class Attempt:
    id: UUID
    number: int


class RunStore:
    def __init__(
        self,
        sessions: SessionFactory,
        settings: Settings,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._now = now

    # --- worker operations -------------------------------------------------

    def claim(self, run_id: UUID) -> Claim | None:
        """Take ownership of a pending run that is due. Returns None if there is
        nothing to do, which is the normal result of a duplicate message."""
        now = self._now()
        with self._sessions.begin() as session:
            benchmark = _lock_benchmark_of(session, run_id)
            if benchmark is None or benchmark.status not in (
                BenchmarkStatus.PENDING,
                BenchmarkStatus.RUNNING,
            ):
                return None
            run = session.scalar(
                update(BenchmarkRun)
                .where(
                    BenchmarkRun.id == run_id,
                    BenchmarkRun.status == RunStatus.PENDING,
                    or_(
                        BenchmarkRun.next_attempt_at.is_(None), BenchmarkRun.next_attempt_at <= now
                    ),
                )
                .values(
                    status=RunStatus.GENERATING,
                    claim_token=uuid4(),
                    claim_count=BenchmarkRun.claim_count + 1,
                    lease_expires_at=self._lease(0),
                    next_attempt_at=None,
                    started_at=func.coalesce(BenchmarkRun.started_at, now),
                )
                .returning(BenchmarkRun)
            )
            if run is None:
                return None
            if benchmark.status is BenchmarkStatus.PENDING:
                benchmark.status = BenchmarkStatus.RUNNING
                benchmark.started_at = now
            assert run.claim_token
            assert run.started_at
            return Claim(
                run_id=run.id,
                token=run.claim_token,
                benchmark_id=benchmark.id,
                correlation_id=run.correlation_id,
                run_index=run.run_index,
                model=ModelSnapshot.model_validate(run.model_snapshot),
                prompt=benchmark.user_prompt,
                task_version=benchmark.task_version,
                started_at=run.started_at,
                saved_response=session.scalar(
                    select(GeneratedArtifact.content).where(
                        GeneratedArtifact.run_id == run_id,
                        GeneratedArtifact.kind == ArtifactKind.RESPONSE,
                    )
                ),
            )

    def begin_attempt(self, claim: Claim) -> Attempt:
        """Record a provider request before it is sent, and hold its worst-case
        cost against the budget. Raises BudgetExceededError if it does not fit."""
        with self._sessions.begin() as session:
            benchmark = _lock_benchmark(session, claim.benchmark_id)
            run = self._owned(session, claim)
            price = current_price(session, claim.model.provider, claim.model.model, self._now())
            reserved = (
                worst_case_cost(
                    price, claim.model.system_prompt + claim.prompt, claim.model.max_output_tokens
                )
                if price
                else None
            )
            if benchmark.budget_usd is not None:
                committed = _committed_cost(session, claim.benchmark_id)
                if reserved is None or committed + reserved > benchmark.budget_usd:
                    raise BudgetExceededError(
                        f"${committed:.4f} of ${benchmark.budget_usd:.4f} is committed and the "
                        f"next request could cost up to ${reserved or 0:.4f}"
                    )
            run.attempt_count += 1
            run.lease_expires_at = self._lease(claim.model.timeout_seconds)
            attempt = ModelAttempt(
                run_id=run.id,
                attempt_number=run.attempt_count,
                started_at=self._now(),
                pricing_id=price.id if price else None,
                reserved_cost_usd=reserved,
            )
            session.add(attempt)
            session.flush()
            return Attempt(attempt.id, attempt.attempt_number)

    def record_attempt(self, claim: Claim, attempt: Attempt, result: GenerationResult) -> None:
        """Save what the provider returned. On success this also saves the response
        and moves the run on, atomically, so it is never requested again."""
        with self._sessions.begin() as session:
            run = self._owned(session, claim)
            row = session.get_one(ModelAttempt, attempt.id)
            row.finished_at = self._now()
            row.latency_ms = result.latency_ms
            row.provider_request_id = result.request_id
            row.reported_model = result.model
            row.finish_reason = result.finish_reason
            row.input_tokens = result.input_tokens
            row.output_tokens = result.output_tokens
            self._record_cost(session, row, result)
            if result.error:
                row.status = AttemptStatus.FAILED
                row.possibly_billed = result.error.possibly_billed
                row.error_category = result.error.category
                row.error_message = result.error.message
                return
            row.status = AttemptStatus.SUCCEEDED
            _save_artifact(
                session,
                run.id,
                ArtifactKind.RESPONSE,
                result.text,
                self._settings.max_response_bytes,
            )
            self._move(run, RunStatus.VALIDATING_PATCH, lease_for=0)

    def advance(self, claim: Claim, status: RunStatus, lease_for: float) -> None:
        with self._sessions.begin() as session:
            self._move(self._owned(session, claim), status, lease_for)

    def save_patch(self, claim: Claim, patch: str) -> None:
        with self._sessions.begin() as session:
            run = self._owned(session, claim)
            _save_artifact(
                session, run.id, ArtifactKind.PATCH, patch, self._settings.max_patch_bytes
            )

    def release_for_retry(
        self, claim: Claim, delay_seconds: float, *, sandbox_failure: bool = False
    ) -> int:
        """Return the run to `pending`. Returns its sandbox failure count."""
        with self._sessions.begin() as session:
            run = self._owned(session, claim)
            check_transition(run.status, RunStatus.PENDING)
            run.status = RunStatus.PENDING
            run.claim_token = run.lease_expires_at = run.last_dispatched_at = None
            run.next_attempt_at = self._now() + timedelta(seconds=delay_seconds)
            run.sandbox_failure_count += sandbox_failure
            return run.sandbox_failure_count

    def sandbox_failures(self, claim: Claim) -> int:
        with self._sessions() as session:
            return self._owned(session, claim).sandbox_failure_count

    def finish(
        self,
        claim: Claim,
        outcome: Outcome,
        error: str | None = None,
        evaluation: dict[str, Any] | None = None,
        sandbox_log: str | None = None,
    ) -> None:
        with self._sessions.begin() as session:
            benchmark = _lock_benchmark(session, claim.benchmark_id)
            run = self._owned(session, claim)
            if evaluation:
                session.add(EvaluationResult(run_id=run.id, **evaluation))
            if sandbox_log:
                limit = 3 * self._settings.sandbox_max_output_bytes
                _save_artifact(session, run.id, ArtifactKind.SANDBOX_LOG, sandbox_log, limit)
            self._end(run, outcome, error)
            self._update_progress(session, benchmark)

    def is_cancelled(self, benchmark_id: UUID) -> bool:
        with self._sessions() as session:
            status = session.scalar(select(Benchmark.status).where(Benchmark.id == benchmark_id))
        return status in (BenchmarkStatus.CANCELLING, BenchmarkStatus.CANCELLED)

    # --- operations from outside a worker -----------------------------------

    def cancel(self, session: Session, benchmark_id: UUID) -> Benchmark:
        """Cancel pending runs now. Active runs stop at their next checkpoint."""
        benchmark = _lock_benchmark(session, benchmark_id)
        if benchmark.status in (BenchmarkStatus.PENDING, BenchmarkStatus.RUNNING):
            benchmark.status = BenchmarkStatus.CANCELLING
            for run in session.scalars(
                select(BenchmarkRun)
                .where(
                    BenchmarkRun.benchmark_id == benchmark_id,
                    BenchmarkRun.status == RunStatus.PENDING,
                )
                .with_for_update()
            ):
                self._end(run, Outcome.CANCELLED, "benchmark cancelled")
            self._update_progress(session, benchmark)
        return benchmark

    def expired_runs(self) -> list[UUID]:
        with self._sessions() as session:
            return list(session.scalars(select(BenchmarkRun.id).where(*self._expired())))

    def recover(self, run_id: UUID) -> bool:
        """Take a run back from a worker whose lease expired. Returns True if the
        run is pending again."""
        with self._sessions.begin() as session:
            benchmark = _lock_benchmark_of(session, run_id)
            run = session.scalar(
                select(BenchmarkRun)
                .where(BenchmarkRun.id == run_id, *self._expired())
                .with_for_update()
            )
            if run is None or benchmark is None:
                return False  # The worker finished, or another reconciler was faster.
            session.execute(
                update(ModelAttempt)
                .where(ModelAttempt.run_id == run_id, ModelAttempt.status == AttemptStatus.STARTED)
                .values(
                    status=AttemptStatus.ABANDONED,
                    finished_at=self._now(),
                    error_message="worker stopped before recording a result; may have been billed",
                )
            )
            if benchmark.status is BenchmarkStatus.CANCELLING:
                self._end(run, Outcome.CANCELLED, "benchmark cancelled")
            elif run.claim_count >= self._settings.max_claims:
                self._end(run, Outcome.WORKER_LOST, f"worker lost {run.claim_count} times")
            else:
                check_transition(run.status, RunStatus.PENDING)
                run.status = RunStatus.PENDING
                run.claim_token = run.lease_expires_at = None
                run.last_dispatched_at = run.next_attempt_at = None
                return True
            self._update_progress(session, benchmark)
            return False

    def undispatched_runs(self, limit: int = 500) -> list[UUID]:
        """Pending runs that are due and whose message was never sent, or was sent
        long enough ago that it may be lost."""
        now = self._now()
        stale = now - timedelta(seconds=self._settings.redispatch_after_seconds)
        with self._sessions() as session:
            return list(
                session.scalars(
                    select(BenchmarkRun.id)
                    .where(
                        BenchmarkRun.status == RunStatus.PENDING,
                        func.coalesce(BenchmarkRun.next_attempt_at, now) <= now,
                        func.coalesce(BenchmarkRun.last_dispatched_at, stale) <= stale,
                    )
                    .order_by(BenchmarkRun.created_at)
                    .limit(limit)
                )
            )

    # --- internals ----------------------------------------------------------

    def _expired(self) -> tuple[Any, ...]:
        return (BenchmarkRun.status.in_(ACTIVE), BenchmarkRun.lease_expires_at < self._now())

    def _lease(self, seconds: float) -> datetime:
        return self._now() + timedelta(seconds=seconds + self._settings.lease_margin_seconds)

    def _owned(self, session: Session, claim: Claim) -> BenchmarkRun:
        run = session.scalar(
            select(BenchmarkRun)
            .where(BenchmarkRun.id == claim.run_id, BenchmarkRun.claim_token == claim.token)
            .with_for_update()
        )
        if run is None:
            raise LeaseLostError
        return run

    def _move(self, run: BenchmarkRun, status: RunStatus, lease_for: float) -> None:
        check_transition(run.status, status)
        logger.info("run status changed", extra={"from_status": run.status, "to_status": status})
        run.status = status
        run.lease_expires_at = self._lease(lease_for)

    def _end(self, run: BenchmarkRun, outcome: Outcome, error: str | None) -> None:
        status = status_for(outcome)
        check_transition(run.status, status)
        run.status = status
        run.outcome = outcome
        run.error_message = error[:2_000] if error else None
        run.finished_at = self._now()
        run.claim_token = run.lease_expires_at = run.next_attempt_at = None

    def _update_progress(self, session: Session, benchmark: Benchmark) -> None:
        """Recount instead of incrementing, so progress cannot drift."""
        session.flush()
        rows = session.execute(
            select(BenchmarkRun.status, func.count())
            .where(BenchmarkRun.benchmark_id == benchmark.id)
            .group_by(BenchmarkRun.status)
        )
        counts: dict[RunStatus, int] = {row[0]: row[1] for row in rows}
        finished = sum(count for status, count in counts.items() if status in TERMINAL)
        benchmark.completed_run_count = counts.get(RunStatus.COMPLETED, 0)
        benchmark.failed_run_count = finished - benchmark.completed_run_count
        if finished == benchmark.expected_run_count:
            cancelled = benchmark.status is BenchmarkStatus.CANCELLING
            benchmark.status = BenchmarkStatus.CANCELLED if cancelled else BenchmarkStatus.COMPLETED
            benchmark.finished_at = self._now()

    def _record_cost(self, session: Session, row: ModelAttempt, result: GenerationResult) -> None:
        if row.pricing_id is None:
            return
        price = session.get_one(PricingConfiguration, row.pricing_id)
        if result.input_tokens is not None and result.output_tokens is not None:
            row.input_cost_usd = token_cost(result.input_tokens, price.input_per_million)
            row.output_cost_usd = token_cost(result.output_tokens, price.output_per_million)
        elif result.error and not result.error.possibly_billed:
            row.reserved_cost_usd = Decimal(0)


def _lock_benchmark(session: Session, benchmark_id: UUID) -> Benchmark:
    # The caller may have loaded the row before it was locked, so read it again.
    return session.scalars(
        select(Benchmark)
        .where(Benchmark.id == benchmark_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def _lock_benchmark_of(session: Session, run_id: UUID) -> Benchmark | None:
    owner = select(BenchmarkRun.benchmark_id).where(BenchmarkRun.id == run_id).scalar_subquery()
    return session.scalar(select(Benchmark).where(Benchmark.id == owner).with_for_update())


def _committed_cost(session: Session, benchmark_id: UUID) -> Decimal:
    """Known costs, plus the reservation of every request whose cost is unknown."""
    known = ModelAttempt.input_cost_usd + ModelAttempt.output_cost_usd
    return session.scalar(
        select(func.coalesce(func.sum(func.coalesce(known, ModelAttempt.reserved_cost_usd)), 0))
        .join(BenchmarkRun, BenchmarkRun.id == ModelAttempt.run_id)
        .where(BenchmarkRun.benchmark_id == benchmark_id)
    ) or Decimal(0)


def _save_artifact(
    session: Session, run_id: UUID, kind: ArtifactKind, content: str, max_bytes: int
) -> None:
    """Store text once per run and kind. PostgreSQL text cannot hold NUL."""
    data = content.replace("\0", "\ufffd").encode(errors="replace")
    stored = data[:max_bytes].decode(errors="ignore")
    existing = session.scalar(
        select(GeneratedArtifact).where(
            GeneratedArtifact.run_id == run_id, GeneratedArtifact.kind == kind
        )
    )
    artifact = existing or GeneratedArtifact(run_id=run_id, kind=kind)
    artifact.content = stored
    artifact.size_bytes = len(data)
    artifact.sha256 = hashlib.sha256(data).hexdigest()
    artifact.truncated = len(data) > max_bytes
    session.add(artifact)
