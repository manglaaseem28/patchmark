"""Publishes runs to the queue. Best effort: a run that is not published stays
pending in the database and the reconciler publishes it later (ADR 0002)."""

import logging
from collections.abc import Callable, Sequence
from uuid import UUID

from sqlalchemy import update

from patchmark.core.database import SessionFactory
from patchmark.models import BenchmarkRun
from patchmark.models.base import utcnow

logger = logging.getLogger(__name__)

SendRun = Callable[[UUID, float], None]


class Dispatcher:
    def __init__(self, sessions: SessionFactory, send: SendRun) -> None:
        self._sessions = sessions
        self._send = send

    def dispatch(self, run_ids: Sequence[UUID], delay_seconds: float = 0) -> int:
        """Call only after the runs are committed. Returns how many were sent."""
        sent: list[UUID] = []
        for run_id in run_ids:
            try:
                self._send(run_id, delay_seconds)
            except Exception as error:
                # Whatever broke will break the rest too; leave them for later.
                logger.warning(
                    "queue unavailable, runs stay pending",
                    extra={"unsent": len(run_ids) - len(sent), "error": type(error).__name__},
                )
                break
            sent.append(run_id)
        if sent:
            with self._sessions.begin() as session:
                session.execute(
                    update(BenchmarkRun)
                    .where(BenchmarkRun.id.in_(sent))
                    .values(last_dispatched_at=utcnow())
                )
        return len(sent)
