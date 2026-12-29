"""What routes receive. Built once in `app.py`, or by a test."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query, Request

from patchmark.core.config import Settings
from patchmark.core.database import SessionFactory
from patchmark.orchestration.dispatch import SendRun


@dataclass(frozen=True)
class Services:
    settings: Settings
    # Routes open sessions themselves, so a change is committed before the response is
    # sent and before its runs are queued.
    sessions: SessionFactory
    send_run: SendRun


def _services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


Injected = Annotated[Services, Depends(_services)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]
