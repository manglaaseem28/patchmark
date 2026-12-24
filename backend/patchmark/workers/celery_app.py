"""Celery configuration and the function that enqueues a run.

The API imports this module, so it must not import the task code: that would pull
in Docker and the provider SDKs.
"""

from uuid import UUID

from celery import Celery

from patchmark.core.config import get_settings

EXECUTE_RUN = "patchmark.execute_run"
RECONCILE = "patchmark.reconcile"
REPORT_STATUS = "patchmark.report_status"

_settings = get_settings()

app = Celery("patchmark", broker=_settings.redis_url, include=["patchmark.workers.tasks"])
app.conf.update(
    task_ignore_result=True,
    # Redeliver if a worker dies mid-task. Duplicates are harmless (ADR 0003).
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_hijack_root_logger=False,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "visibility_timeout": 3600,
        "socket_connect_timeout": 2,
        "socket_timeout": 10,
    },
    beat_schedule={
        "reconcile": {"task": RECONCILE, "schedule": _settings.reconcile_interval_seconds},
        "report-status": {"task": REPORT_STATUS, "schedule": _settings.status_interval_seconds},
    },
)


def send_run(run_id: UUID, delay_seconds: float) -> None:
    app.send_task(EXECUTE_RUN, args=[str(run_id)], countdown=delay_seconds, retry=False)
