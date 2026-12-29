"""Environment checks. Reports what is missing without ever showing a secret."""

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from sqlalchemy.exc import SQLAlchemyError

from patchmark.core.config import ProviderSecrets, Settings
from patchmark.core.database import get_session_factory, session_scope
from patchmark.providers.catalog import PROVIDERS
from patchmark.providers.registry import ProviderRegistry
from patchmark.sandbox.base import SandboxInfrastructureError
from patchmark.sandbox.docker import DockerSandbox
from patchmark.services import system


class Level(StrEnum):
    OK = "ok"
    WARNING = "warning"
    PROBLEM = "problem"


@dataclass(frozen=True)
class Finding:
    level: Level
    subject: str
    message: str


def run_checks(settings: Settings) -> list[Finding]:
    findings = [check(settings) for check in _CHECKS]
    configured = ProviderRegistry(ProviderSecrets()).credential_status()
    for info in PROVIDERS.values():
        if info.credential_env_var is None:
            continue
        findings.append(
            Finding(Level.OK, info.display_name, f"{info.credential_env_var} is set")
            if configured[info.name]
            else Finding(
                Level.WARNING,
                info.display_name,
                f"{info.credential_env_var} is not set; only needed to run its models",
            )
        )
    return findings


def _database(settings: Settings) -> Finding:
    with get_session_factory()() as session:
        state = system.database_state(session)
    match state:
        case system.DatabaseState.UNREACHABLE:
            return Finding(Level.PROBLEM, "PostgreSQL", "not reachable; run `make infra`")
        case system.DatabaseState.OUTDATED:
            return Finding(Level.PROBLEM, "PostgreSQL", "schema is out of date; run `make migrate`")
    return Finding(Level.OK, "PostgreSQL", f"reachable, schema {system.expected_schema()}")


def _redis(settings: Settings) -> Finding:
    if not system.queue_reachable(settings):
        return Finding(Level.PROBLEM, "Redis", "not reachable; run `make infra`")
    return Finding(Level.OK, "Redis", "reachable")


def _docker(settings: Settings) -> Finding:
    if shutil.which("docker") is None:
        return Finding(Level.PROBLEM, "Docker", "the docker command is not installed")
    sandbox = DockerSandbox(settings)
    try:
        sandbox.remove_stale(timedelta(hours=1))
    except SandboxInfrastructureError:
        return Finding(Level.PROBLEM, "Docker", "the Docker daemon is not reachable")
    for image in settings.sandbox_images.values():
        try:
            sandbox.image_id(image)
        except SandboxInfrastructureError:
            return Finding(Level.PROBLEM, "Docker", f"{image} is missing; run `make sandbox-build`")
    return Finding(Level.OK, "Docker", "reachable, sandbox image present")


def _worker(settings: Settings) -> Finding:
    try:
        with session_scope() as session:
            running = system.worker_report(session, settings).running
    except SQLAlchemyError:
        return Finding(Level.WARNING, "Worker", "unknown; the database is not ready")
    if not running:
        return Finding(Level.WARNING, "Worker", "not running; start it with `make worker`")
    return Finding(Level.OK, "Worker", "running")


_CHECKS: list[Callable[[Settings], Finding]] = [_database, _redis, _docker, _worker]
