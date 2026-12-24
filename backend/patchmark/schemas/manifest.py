"""The benchmark task format: manifest plus files. See docs/benchmark-tasks.md."""

import hashlib
import json
import re
from pathlib import PurePosixPath
from typing import Annotated, Self

from pydantic import AfterValidator, Field, field_validator, model_validator

from patchmark.models.enums import Category, Difficulty
from patchmark.schemas.common import NonEmpty, Schema, ShortText, Slug

MAX_FILES = 200
MAX_FILE_BYTES = 200_000
MAX_SNAPSHOT_BYTES = 2_000_000

# Files pytest or Python load implicitly. A patch that adds one could change how
# tests are collected or run, so they are protected wherever they appear.
ALWAYS_PROTECTED_NAMES = frozenset(
    {
        "conftest.py",
        "pytest.ini",
        ".pytest.ini",
        "pytest.toml",
        ".pytest.toml",
        "pyproject.toml",
        "tox.ini",
        "setup.cfg",
        "setup.py",
        "sitecustomize.py",
        "usercustomize.py",
    }
)

_PATH_CHARS = re.compile(r"^[A-Za-z0-9_.\-/]+$")
_PYTEST_FLAGS = frozenset({"-q", "-v", "-x"})


def normalize_path(value: str) -> str:
    """Validate a workspace-relative POSIX path. Rejects anything ambiguous
    instead of trying to repair it."""
    path = value.removesuffix("/")
    parts = path.split("/")
    if not _PATH_CHARS.match(path) or path.startswith("/"):
        raise ValueError(f"not a plain relative path: {value!r}")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"path has empty or relative segments: {value!r}")
    if ".git" in parts:
        raise ValueError(f"path is inside .git: {value!r}")
    return path


def is_within(path: str, directory: str) -> bool:
    return path == directory or path.startswith(f"{directory}/")


RelativePath = Annotated[str, AfterValidator(normalize_path)]


def _validate_command(command: list[str]) -> list[str]:
    """Only pytest with plain paths and a few harmless flags. Options such as `-p`
    or `-c` could load arbitrary plugins or configuration."""
    if not command or command[0] != "pytest":
        raise ValueError("only pytest commands are supported")
    paths = [arg for arg in command[1:] if arg not in _PYTEST_FLAGS]
    if not paths:
        raise ValueError("the command must name at least one test path")
    return [
        "pytest",
        *(arg if arg in _PYTEST_FLAGS else normalize_path(arg) for arg in command[1:]),
    ]


PytestCommand = Annotated[list[str], AfterValidator(_validate_command)]


class EvaluationConfig(Schema):
    command: PytestCommand
    # Checks behaviour that worked before the change. Without it, the platform
    # reports regressions as "not covered" instead of claiming there are none.
    regression_command: PytestCommand | None = None
    timeout_seconds: int = Field(default=60, ge=1, le=600)


class ResourceLimits(Schema):
    cpu_limit: float = Field(default=1, gt=0, le=4)
    memory_mb: int = Field(default=512, ge=64, le=4096)


class TaskDefinition(Schema):
    """The part of a manifest that affects evaluation. Frozen per version."""

    environment: str = "python-3.13"
    allowed_paths: list[RelativePath] = Field(min_length=1, max_length=50)
    evaluation: EvaluationConfig
    resources: ResourceLimits = ResourceLimits()
    visible_test_instructions: str = Field(default="", max_length=5_000)


def _validate_files(files: dict[str, str]) -> dict[str, str]:
    if len(files) > MAX_FILES:
        raise ValueError(f"too many files (limit {MAX_FILES})")
    total = 0
    for path, content in files.items():
        if normalize_path(path) != path:
            raise ValueError(f"not a file path: {path!r}")
        size = len(content.encode())
        if size > MAX_FILE_BYTES:
            raise ValueError(f"{path} is larger than {MAX_FILE_BYTES} bytes")
        total += size
    if total > MAX_SNAPSHOT_BYTES:
        raise ValueError(f"snapshot is larger than {MAX_SNAPSHOT_BYTES} bytes")
    parents = {str(parent) for path in files for parent in PurePosixPath(path).parents}
    if clash := parents & files.keys():
        raise ValueError(f"path is both a file and a directory: {sorted(clash)[0]}")
    return files


FileMap = Annotated[dict[str, str], AfterValidator(_validate_files)]


class TaskVersionContent(TaskDefinition):
    """A complete, self-contained task version."""

    problem_statement: NonEmpty = Field(max_length=20_000)
    expected_behavior: NonEmpty = Field(max_length=10_000)
    source_files: FileMap
    evaluation_files: FileMap
    mock_patches: dict[str, str] = Field(default_factory=dict)
    source_reference: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if not self.source_files:
            raise ValueError("source_files must not be empty")
        commands = [self.evaluation.command, self.evaluation.regression_command or []]
        available = self.source_files.keys() | self.evaluation_files.keys()
        for path in (arg for command in commands for arg in command[1:]):
            if path in _PYTEST_FLAGS:
                continue
            if not any(is_within(file, path) for file in available):
                raise ValueError(f"the evaluation command refers to missing path {path!r}")
        for allowed in self.allowed_paths:
            if any(is_within(file, allowed) for file in self.evaluation_files):
                raise ValueError(f"allowed path {allowed!r} contains evaluation files")
        return self

    def definition(self) -> TaskDefinition:
        return TaskDefinition(**self.model_dump(include=set(TaskDefinition.model_fields)))

    def checksum(self) -> str:
        return checksum_json(self.model_dump(mode="json", exclude={"source_reference"}))


class TaskMetadata(Schema):
    name: ShortText
    description: NonEmpty = Field(max_length=5_000)
    language: str = Field(default="python", pattern="^python$")
    difficulty: Difficulty
    category: Category
    tags: list[Slug] = Field(default_factory=list, max_length=20)


class TaskManifest(TaskMetadata, TaskDefinition):
    """`task.yaml`. File contents live next to it on disk."""

    id: Slug
    version: int = Field(ge=1)
    problem_statement: NonEmpty = Field(max_length=20_000)
    expected_behavior: NonEmpty = Field(max_length=10_000)

    @field_validator("description", mode="after")
    @classmethod
    def _single_paragraph(cls, value: str) -> str:
        return " ".join(value.split())


def checksum_json(value: object) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()
