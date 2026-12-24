"""The execution interface. Nothing here knows about Docker."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol

from pydantic import BaseModel, Field

SuiteName = Literal["target", "regression"]


class SuiteSpec(BaseModel):
    name: SuiteName
    command: list[str]
    timeout_seconds: int


@dataclass(frozen=True)
class SandboxRequest:
    environment: str
    source_files: dict[str, str]
    protected_files: dict[str, str]
    patch: str | None
    suites: list[SuiteSpec]
    cpu_limit: float
    memory_mb: int
    label: str  # Identifies the run on the container, for operators.


class TestCase(BaseModel):
    __test__ = False  # Not a pytest class.

    name: str
    outcome: Literal["passed", "failed", "error", "skipped"]
    duration_ms: int
    message: str = ""


class SuiteResult(BaseModel):
    name: SuiteName
    exit_code: int
    timed_out: bool
    duration_ms: int
    output: str
    output_truncated: bool
    tests: list[TestCase] | None = Field(description="Null when pytest wrote no report")


class SandboxStatus(StrEnum):
    FINISHED = "finished"
    TIMED_OUT = "timed_out"  # The whole container hit its deadline.
    CRASHED = "crashed"  # The container started but produced no result.
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class SandboxResult:
    status: SandboxStatus
    duration_ms: int
    image: str
    image_id: str
    suites: list[SuiteResult]
    patch_error: str | None = None
    oom_killed: bool = False


class SandboxInfrastructureError(Exception):
    """Docker itself failed. Says nothing about the evaluated code; retryable."""


class Sandbox(Protocol):
    def run(self, request: SandboxRequest, should_cancel: Callable[[], bool]) -> SandboxResult: ...
