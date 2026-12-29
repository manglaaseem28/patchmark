from fastapi import APIRouter, Request, Response

from patchmark.api.dependencies import Injected
from patchmark.api.schemas import Health, Limits, Readiness, SystemStatus
from patchmark.services import system

health = APIRouter(tags=["system"])
router = APIRouter(prefix="/system", tags=["system"])


@health.get("/health")
def get_health() -> Health:
    """The process answers. Says nothing about the database."""
    return Health()


@health.get("/ready", responses={503: {"model": Readiness}})
def get_readiness(services: Injected, response: Response) -> Readiness:
    """Whether requests can be served."""
    with services.sessions() as session:
        database = system.database_state(session)
    ready = database is system.DatabaseState.OK
    if not ready:
        response.status_code = 503
    return Readiness(
        ready=ready, database=database, queue_reachable=system.queue_reachable(services.settings)
    )


@router.get("/status")
def get_status(request: Request, services: Injected) -> SystemStatus:
    settings = services.settings
    with services.sessions() as session:
        worker = system.worker_report(session, settings)
        activity = system.activity(session)
    return SystemStatus(
        version=request.app.version,
        queue_reachable=system.queue_reachable(settings),
        worker=worker,
        activity=activity,
        limits=Limits(
            max_runs_per_model=settings.max_runs_per_model,
            default_max_output_tokens=settings.default_max_output_tokens,
            generation_timeout_seconds=settings.generation_timeout_seconds,
        ),
    )
