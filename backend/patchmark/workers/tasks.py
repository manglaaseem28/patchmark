"""Celery entry points. Thin wrappers around the orchestration package."""

import logging
from datetime import timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID

from celery.signals import setup_logging, worker_ready
from sqlalchemy.dialects.postgresql import insert

from patchmark.core.config import ProviderSecrets, get_settings
from patchmark.core.database import get_session_factory
from patchmark.core.logging import configure_logging, log_context
from patchmark.models import ComponentStatus
from patchmark.models.base import utcnow
from patchmark.orchestration.dispatch import Dispatcher
from patchmark.orchestration.executor import RunExecutor
from patchmark.orchestration.recovery import reconcile as reconcile_runs
from patchmark.orchestration.store import RunStore
from patchmark.providers.registry import ProviderRegistry
from patchmark.sandbox.base import SandboxInfrastructureError
from patchmark.sandbox.docker import DockerSandbox
from patchmark.workers.celery_app import EXECUTE_RUN, RECONCILE, REPORT_STATUS, app, send_run

logger = logging.getLogger(__name__)

# Longer than any run can take, so only orphans are removed.
_STALE_CONTAINER_AGE = timedelta(hours=1)


@lru_cache
def _store() -> RunStore:
    return RunStore(get_session_factory(), get_settings())


@lru_cache
def _dispatcher() -> Dispatcher:
    return Dispatcher(get_session_factory(), send_run)


@lru_cache
def _providers() -> ProviderRegistry:
    return ProviderRegistry(ProviderSecrets())


@lru_cache
def _sandbox() -> DockerSandbox:
    return DockerSandbox(get_settings())


@setup_logging.connect
def _setup_logging(**_: Any) -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)


@worker_ready.connect
def _report_on_start(**_: Any) -> None:
    app.send_task(REPORT_STATUS)
    app.send_task(RECONCILE)


@app.task(name=EXECUTE_RUN, bind=True)
def execute_run(self: Any, run_id: str) -> None:
    with log_context(worker_task_id=self.request.id):
        RunExecutor(_store(), _providers(), _sandbox(), _dispatcher(), get_settings()).execute(
            UUID(run_id)
        )


@app.task(name=RECONCILE)
def reconcile() -> None:
    reconcile_runs(_store(), _dispatcher())


@app.task(name=REPORT_STATUS)
def report_status() -> None:
    """Publish what only the worker can see, for the API to display."""
    images: dict[str, bool] = {}
    error = None
    for environment, image in get_settings().sandbox_images.items():
        try:
            _sandbox().image_id(image)
            images[environment] = True
        except SandboxInfrastructureError as failure:
            images[environment] = False
            error = str(failure)
    try:
        _sandbox().remove_stale(_STALE_CONTAINER_AGE)
        docker_available = True
    except SandboxInfrastructureError as failure:
        docker_available = False
        error = str(failure)
    details = {
        "docker_available": docker_available,
        "images": images,
        "error": error,
        "credentials": _providers().credential_status(),
    }
    values = {"details": details, "reported_at": utcnow()}
    with get_session_factory().begin() as session:
        session.execute(
            insert(ComponentStatus)
            .values(component="worker", **values)
            .on_conflict_do_update(index_elements=["component"], set_=values)
        )
