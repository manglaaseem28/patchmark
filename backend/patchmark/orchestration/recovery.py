"""Periodic repair: the database says what should be happening, so make it so."""

import logging

from patchmark.orchestration.dispatch import Dispatcher
from patchmark.orchestration.store import RunStore

logger = logging.getLogger(__name__)


def reconcile(store: RunStore, dispatcher: Dispatcher) -> tuple[int, int]:
    """Recover runs from dead workers, then publish everything that is due.
    Safe to run concurrently. Returns (recovered, published)."""
    recovered = sum(store.recover(run_id) for run_id in store.expired_runs())
    due = store.undispatched_runs()
    published = dispatcher.dispatch(due) if due else 0
    if recovered or published:
        logger.info("reconciled", extra={"recovered": recovered, "published": published})
    return recovered, published
