"""Environment checks. Reports what is missing without ever showing a secret."""

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

import redis
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from patchmark.core.config import REPO_ROOT, ProviderSecrets, Settings
from patchmark.core.database import get_engine, session_scope
from patchmark.models import ComponentStatus
from patchmark.models.base import utcnow
from patchmark.providers.catalog import PROVIDERS
from patchmark.providers.registry import ProviderRegistry
from patchmark.sandbox.base import SandboxInfrastructureError
from patchmark.sandbox.docker import DockerSandbox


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
    script = ScriptDirectory.from_config(Config(REPO_ROOT / "backend" / "alembic.ini"))
    try:
        with get_engine().connect() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
    except SQLAlchemyError:
        return Finding(Level.PROBLEM, "PostgreSQL", "not reachable; run `make infra`")
    if current != script.get_current_head():
        return Finding(Level.PROBLEM, "PostgreSQL", "schema is out of date; run `make migrate`")
    return Finding(Level.OK, "PostgreSQL", f"reachable, schema {current}")


def _redis(settings: Settings) -> Finding:
    try:
        redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2).ping()
    except redis.RedisError:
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
            reported = session.scalar(
                select(ComponentStatus.reported_at).where(ComponentStatus.component == "worker")
            )
    except SQLAlchemyError:
        return Finding(Level.WARNING, "Worker", "unknown; the database is not ready")
    if reported is None or utcnow() - reported > worker_silence_limit(settings):
        return Finding(Level.WARNING, "Worker", "not running; start it with `make worker`")
    return Finding(Level.OK, "Worker", "running")


def worker_silence_limit(settings: Settings) -> timedelta:
    return timedelta(seconds=3 * settings.status_interval_seconds)


_CHECKS: list[Callable[[Settings], Finding]] = [_database, _redis, _docker, _worker]
