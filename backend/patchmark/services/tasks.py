"""Benchmark tasks and their immutable versions."""

from pathlib import Path

import yaml
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from patchmark.core.errors import ConflictError, InvalidRequestError, NotFoundError
from patchmark.models import BenchmarkTask, BenchmarkTaskVersion
from patchmark.schemas.manifest import (
    TaskDefinition,
    TaskManifest,
    TaskMetadata,
    TaskVersionContent,
    checksum_json,
)

_IGNORED_PARTS = {"__pycache__", ".pytest_cache", ".DS_Store"}


def get_task(session: Session, slug: str) -> BenchmarkTask:
    task = session.scalar(select(BenchmarkTask).where(BenchmarkTask.slug == slug))
    if task is None:
        raise NotFoundError(f"task {slug!r} does not exist")
    return task


def get_version(session: Session, slug: str, version: int | None = None) -> BenchmarkTaskVersion:
    """A specific version, or the latest one."""
    query = (
        select(BenchmarkTaskVersion)
        .join(BenchmarkTask)
        .where(BenchmarkTask.slug == slug)
        .order_by(BenchmarkTaskVersion.version.desc())
        .limit(1)
    )
    if version is not None:
        query = query.where(BenchmarkTaskVersion.version == version)
    found = session.scalar(query)
    if found is None:
        get_task(session, slug)  # Says so if the task itself is what is missing.
        raise NotFoundError(f"task {slug!r} has no version {version}")
    return found


def create_task(
    session: Session, slug: str, metadata: TaskMetadata, content: TaskVersionContent
) -> BenchmarkTask:
    if session.scalar(select(BenchmarkTask.id).where(BenchmarkTask.slug == slug)):
        raise ConflictError(f"task {slug!r} already exists")
    task = BenchmarkTask(slug=slug, **metadata.model_dump())
    session.add(task)
    _add_version(task, 1, content)
    session.flush()
    return task


def add_version(session: Session, slug: str, content: TaskVersionContent) -> BenchmarkTaskVersion:
    # Lock the task so two concurrent calls cannot pick the same number.
    task = session.scalar(select(BenchmarkTask).where(BenchmarkTask.slug == slug).with_for_update())
    if task is None:
        raise NotFoundError(f"task {slug!r} does not exist")
    latest = session.scalar(
        select(func.max(BenchmarkTaskVersion.version)).where(
            BenchmarkTaskVersion.task_id == task.id
        )
    )
    version = _add_version(task, (latest or 0) + 1, content)
    session.flush()
    return version


def _add_version(
    task: BenchmarkTask, number: int, content: TaskVersionContent
) -> BenchmarkTaskVersion:
    version = BenchmarkTaskVersion(
        version=number,
        problem_statement=content.problem_statement,
        expected_behavior=content.expected_behavior,
        definition=content.definition().model_dump(mode="json"),
        source_files=content.source_files,
        evaluation_files=content.evaluation_files,
        mock_patches=content.mock_patches,
        source_checksum=checksum_json(content.source_files),
        checksum=content.checksum(),
        source_reference=content.source_reference,
    )
    task.versions.append(version)
    return version


# --- import from disk -----------------------------------------------------------


def load_bundle(path: Path) -> tuple[TaskManifest, TaskVersionContent]:
    """Read a task directory: task.yaml, source/, evaluation/ and mock/*.patch."""
    manifest_path = path / "task.yaml" if path.is_dir() else path
    root = manifest_path.parent
    try:
        manifest = TaskManifest.model_validate(yaml.safe_load(manifest_path.read_text()))
        content = TaskVersionContent(
            **manifest.model_dump(include=set(TaskDefinition.model_fields)),
            problem_statement=manifest.problem_statement,
            expected_behavior=manifest.expected_behavior,
            source_files=_read_tree(root / "source"),
            evaluation_files=_read_tree(root / "evaluation"),
            mock_patches={p.stem: p.read_text() for p in sorted((root / "mock").glob("*.patch"))},
        )
    except OSError as error:
        raise InvalidRequestError(f"cannot read {error.filename}") from error
    except (yaml.YAMLError, UnicodeDecodeError, ValidationError) as error:
        raise InvalidRequestError(f"{manifest_path}: {error}") from error
    return manifest, content


def _read_tree(root: Path) -> dict[str, str]:
    files = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink():
            raise InvalidRequestError(f"symbolic links are not supported: {path}")
        if path.is_file() and not _IGNORED_PARTS & set(relative.parts):
            files[relative.as_posix()] = path.read_text()
    return files


def import_bundle(session: Session, path: Path) -> tuple[BenchmarkTaskVersion, bool]:
    """Import a task directory. Importing the same content again changes nothing.
    Returns the version and whether it was created."""
    manifest, content = load_bundle(path)
    metadata = TaskMetadata(**manifest.model_dump(include=set(TaskMetadata.model_fields)))
    task = session.scalar(select(BenchmarkTask).where(BenchmarkTask.slug == manifest.id))
    if task is None:
        if manifest.version != 1:
            raise InvalidRequestError(f"{manifest.id}: the first version must be 1")
        return create_task(session, manifest.id, metadata, content).versions[0], True

    latest = get_version(session, manifest.id)
    if manifest.version <= latest.version:
        existing = get_version(session, manifest.id, manifest.version)
        if existing.checksum != content.checksum():
            raise ConflictError(
                f"{manifest.id} version {manifest.version} already exists with different content;"
                f" set the version to {latest.version + 1}"
            )
        return existing, False
    if manifest.version != latest.version + 1:
        raise InvalidRequestError(f"{manifest.id}: the next version must be {latest.version + 1}")
    for field, value in metadata.model_dump().items():
        setattr(task, field, value)
    return add_version(session, manifest.id, content), True
