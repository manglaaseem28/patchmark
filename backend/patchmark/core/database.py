"""Engine and session construction."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, Select, create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from patchmark.core.config import get_settings

SessionFactory = sessionmaker[Session]


def build_engine(url: str) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        # Error messages end up in logs; the values can be prompts or source code.
        hide_parameters=True,
        connect_args={"connect_timeout": 5, "options": "-c timezone=utc"},
    )


def build_session_factory(engine: Engine) -> SessionFactory:
    return sessionmaker(engine, expire_on_commit=False)


@lru_cache
def get_engine() -> Engine:
    return build_engine(get_settings().database_url)


@lru_cache
def get_session_factory() -> SessionFactory:
    return build_session_factory(get_engine())


def count(session: Session, query: Select[*tuple[Any, ...]]) -> int:
    """How many rows a query finds, ignoring its order. For totals next to a page."""
    rows = query.order_by(None).subquery()
    return session.scalar(select(func.count()).select_from(rows)) or 0


@contextmanager
def session_scope() -> Iterator[Session]:
    """A session that commits on success and rolls back on error."""
    with get_session_factory().begin() as session:
        yield session
