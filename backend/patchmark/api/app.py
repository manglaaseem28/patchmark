"""The REST API. Routes translate between HTTP and the services; rules live there.

This process must never import Docker or a provider SDK (ADR 0001)."""

from importlib.metadata import version

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.routing import APIRoute
from starlette.middleware.trustedhost import TrustedHostMiddleware

from patchmark.api.dashboard import Dashboard
from patchmark.api.dependencies import Services
from patchmark.api.errors import register_error_handlers
from patchmark.api.middleware import RequestMiddleware
from patchmark.api.routes import benchmarks, models, runs, system, tasks
from patchmark.core.config import get_settings
from patchmark.core.database import get_session_factory
from patchmark.core.logging import configure_logging
from patchmark.schemas.common import ErrorResponse
from patchmark.workers.celery_app import send_run

PREFIX = "/api/v1"


def create_app(services: Services) -> FastAPI:
    app = FastAPI(
        title="Patchmark",
        version=version("patchmark"),
        description="Benchmark AI coding assistants. For local use: there is no login.",
        generate_unique_id_function=_operation_id,
    )
    app.state.services = services
    register_error_handlers(app)
    app.include_router(system.health)
    for router in (tasks.router, models.router, benchmarks.router, runs.router, system.router):
        app.include_router(
            router,
            prefix=PREFIX,
            responses={code: {"model": ErrorResponse} for code in (404, 409, 422, 503)},
        )
    if (services.settings.dashboard_dir / "index.html").is_file():
        # Only asked when no route matches, so the API keeps its own 404 and 405 replies.
        app.router.default = Dashboard(directory=services.settings.dashboard_dir)
    else:
        app.add_route("/", lambda _: RedirectResponse("/docs"), include_in_schema=False)
    # Added last to first: CORS is outermost, so a browser can read every error.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=services.settings.allowed_hosts)
    app.add_middleware(RequestMiddleware, allowed_origins=services.settings.cors_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=services.settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "Idempotency-Key"],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )
    return app


def _operation_id(route: APIRoute) -> str:
    return route.name


def build() -> FastAPI:
    """Entry point for uvicorn: `uvicorn --factory patchmark.api.app:build`."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    return create_app(Services(settings, get_session_factory(), send_run))
