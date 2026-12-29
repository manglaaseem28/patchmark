from typing import Annotated

from fastapi import APIRouter, Query

from patchmark.api.dependencies import Injected, Limit, Offset
from patchmark.api.schemas import (
    TaskCreate,
    TaskRead,
    TaskUpdate,
    TaskVersionRead,
    TaskVersionSummary,
)
from patchmark.models.enums import Category, Difficulty
from patchmark.schemas.common import Page
from patchmark.schemas.manifest import TaskVersionContent
from patchmark.services import tasks

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("")
def list_tasks(
    services: Injected,
    search: Annotated[str | None, Query(max_length=200)] = None,
    language: Annotated[str | None, Query(max_length=40)] = None,
    difficulty: Difficulty | None = None,
    category: Category | None = None,
    archived: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[TaskRead]:
    with services.sessions() as session:
        rows, total = tasks.list_tasks(
            session,
            search=search,
            language=language,
            difficulty=difficulty,
            category=category,
            archived=archived,
            limit=limit,
            offset=offset,
        )
        items = [TaskRead.of(task, latest) for task, latest in rows]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("", status_code=201)
def create_task(services: Injected, body: TaskCreate) -> TaskRead:
    with services.sessions.begin() as session:
        return TaskRead.of(tasks.create_task(session, body.id, body.metadata(), body.content()), 1)


@router.get("/{task_id}")
def get_task(services: Injected, task_id: str) -> TaskRead:
    with services.sessions() as session:
        task = tasks.get_task(session, task_id)
        return TaskRead.of(task, tasks.get_version(session, task_id).version)


@router.patch("/{task_id}")
def update_task(services: Injected, task_id: str, body: TaskUpdate) -> TaskRead:
    """Change how a task is described, or archive it."""
    changes = body.model_dump(exclude_unset=True, exclude={"archived"})
    with services.sessions.begin() as session:
        task = tasks.update_task(session, task_id, changes, body.archived)
        return TaskRead.of(task, tasks.get_version(session, task_id).version)


@router.get("/{task_id}/versions")
def list_versions(services: Injected, task_id: str) -> list[TaskVersionSummary]:
    with services.sessions() as session:
        versions = tasks.list_versions(session, task_id)
        return [TaskVersionSummary.model_validate(version) for version in versions]


@router.post("/{task_id}/versions", status_code=201)
def add_version(services: Injected, task_id: str, body: TaskVersionContent) -> TaskVersionRead:
    with services.sessions.begin() as session:
        return TaskVersionRead.of(tasks.add_version(session, task_id, body))


@router.get("/{task_id}/versions/{version}")
def get_version(services: Injected, task_id: str, version: int) -> TaskVersionRead:
    with services.sessions() as session:
        return TaskVersionRead.of(tasks.get_version(session, task_id, version))
