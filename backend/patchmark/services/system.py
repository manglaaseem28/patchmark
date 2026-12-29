"""The state of the database, the queue and the worker. Safe for the API to import:
Docker and credentials are only known through what the worker reports."""

from datetime import datetime, timedelta
from enum import StrEnum
from functools import lru_cache
from typing import Any

import redis
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from patchmark.core.config import REPO_ROOT, Settings
from patchmark.models import Benchmark, BenchmarkRun, ComponentStatus
from patchmark.models.base import utcnow
from patchmark.models.enums import BenchmarkStatus, RunStatus
from patchmark.orchestration.state_machine import ACTIVE


class DatabaseState(StrEnum):
    OK = "ok"
    UNREACHABLE = "unreachable"
    OUTDATED = "outdated"


class WorkerReport(BaseModel):
    running: bool
    last_seen: datetime | None = None
    # Empty until a worker has reported once.
    details: dict[str, Any] = {}


class Activity(BaseModel):
    running_benchmarks: int
    pending_runs: int
    active_runs: int


@lru_cache
def expected_schema() -> str | None:
    config = Config(REPO_ROOT / "backend" / "alembic.ini")
    return ScriptDirectory.from_config(config).get_current_head()


def database_state(session: Session) -> DatabaseState:
    try:
        current = MigrationContext.configure(session.connection()).get_current_revision()
    except SQLAlchemyError:
        return DatabaseState.UNREACHABLE
    return DatabaseState.OK if current == expected_schema() else DatabaseState.OUTDATED


def queue_reachable(settings: Settings) -> bool:
    try:
        with redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2) as client:
            client.ping()
    except redis.RedisError:
        return False
    return True


def worker_silence_limit(settings: Settings) -> timedelta:
    return timedelta(seconds=3 * settings.status_interval_seconds)


def worker_report(session: Session, settings: Settings) -> WorkerReport:
    row = session.get(ComponentStatus, "worker")
    if row is None:
        return WorkerReport(running=False)
    return WorkerReport(
        running=utcnow() - row.reported_at <= worker_silence_limit(settings),
        last_seen=row.reported_at,
        details=row.details,
    )


def activity(session: Session) -> Activity:
    open_runs = select(BenchmarkRun.status, func.count()).where(BenchmarkRun.finished_at.is_(None))
    rows = session.execute(open_runs.group_by(BenchmarkRun.status))
    runs = dict(rows.all())
    running = select(func.count()).where(
        Benchmark.status.in_([BenchmarkStatus.RUNNING, BenchmarkStatus.CANCELLING])
    )
    return Activity(
        running_benchmarks=session.scalar(running) or 0,
        pending_runs=runs.get(RunStatus.PENDING, 0),
        active_runs=sum(runs.get(status, 0) for status in ACTIVE),
    )
