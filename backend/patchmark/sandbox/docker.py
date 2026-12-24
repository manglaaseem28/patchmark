"""Runs evaluations in disposable Docker containers through the Docker CLI.

This is the only module that talks to Docker. It must never be imported by the
API (see tests/unit/test_architecture.py).
"""

import json
import logging
import os
import secrets
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import IO

from pydantic import BaseModel, ValidationError

from patchmark.core.config import Settings
from patchmark.sandbox.base import (
    SandboxInfrastructureError,
    SandboxRequest,
    SandboxResult,
    SandboxStatus,
    SuiteResult,
)

logger = logging.getLogger(__name__)

_POLL_SECONDS = 0.2
_MAX_RESULT_BYTES = 8_000_000
# The Docker CLI gets only what it needs to find the daemon, never API keys.
_CLI_ENV_VARS = ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG")
_PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "NO_PROXY", "ALL_PROXY")


class _RunnerResult(BaseModel):
    patch_error: str | None
    suites: list[SuiteResult]
    oom_killed: bool


class DockerSandbox:
    def __init__(self, settings: Settings, label: str = "patchmark.sandbox") -> None:
        self._settings = settings
        self._label = label  # Marks our containers, for remove_stale().

    def run(self, request: SandboxRequest, should_cancel: Callable[[], bool]) -> SandboxResult:
        image = self._settings.sandbox_images.get(request.environment)
        if image is None:
            raise SandboxInfrastructureError(f"no image for environment {request.environment!r}")
        image_id = self.image_id(image)
        nonce = secrets.token_hex(16)
        name = f"patchmark-{nonce[:12]}"
        deadline = (
            sum(suite.timeout_seconds for suite in request.suites)
            + self._settings.sandbox_startup_grace_seconds
        )
        job = {
            "nonce": nonce,
            "source_files": request.source_files,
            "protected_files": request.protected_files,
            "patch": request.patch,
            "suites": [suite.model_dump() for suite in request.suites],
            "max_output_bytes": self._settings.sandbox_max_output_bytes,
        }
        started = time.monotonic()
        try:
            # Run by image ID, so the recorded ID is the one that executed.
            status, stdout, stderr = self._execute(
                self._command(request, image_id, name), json.dumps(job), deadline, should_cancel
            )
            duration_ms = round((time.monotonic() - started) * 1000)
            result = None
            oom_killed = False
            if status is SandboxStatus.FINISHED:
                result = _parse_result(stdout, nonce)
                oom_killed = self._check_exit(name, stderr, has_result=result is not None)
        finally:
            self._remove(name)
        if status is SandboxStatus.FINISHED and result is None:
            status = SandboxStatus.CRASHED
        return SandboxResult(
            status=status,
            duration_ms=duration_ms,
            image=image,
            image_id=image_id,
            suites=result.suites if result else [],
            patch_error=result.patch_error if result else None,
            oom_killed=oom_killed or (result.oom_killed if result else False),
        )

    def image_id(self, image: str) -> str:
        return _docker("image", "inspect", "--format", "{{.Id}}", image).strip()

    def remove_stale(self, older_than: timedelta) -> int:
        """Remove containers left behind by a worker that died mid-run."""
        listing = _docker("ps", "-aq", "--filter", f"label={self._label}")
        removed = 0
        for container in listing.split():
            try:
                created = _docker("inspect", "--format", "{{.Created}}", container).strip()
            except SandboxInfrastructureError:
                continue  # Finished and removed in the meantime.
            if datetime.now(UTC) - _parse_docker_time(created) > older_than:
                self._remove(container)
                removed += 1
        return removed

    def _command(self, request: SandboxRequest, image_id: str, name: str) -> list[str]:
        workspace = f"rw,nosuid,nodev,noexec,size={self._settings.sandbox_workspace_mb}m"
        memory = f"{request.memory_mb}m"
        proxies = [arg for var in _PROXY_VARS for arg in ("--env", f"{var}=")]
        proxies += [arg for var in _PROXY_VARS for arg in ("--env", f"{var.lower()}=")]
        return [
            *("docker", "run", "--interactive", "--init", "--pull=never", f"--name={name}"),
            *(f"--label={self._label}=true", f"--label=patchmark.run={request.label}"),
            *("--network=none", "--read-only", "--user=10001:10001", "--cap-drop=ALL"),
            *("--security-opt=no-new-privileges", "--ipc=none", "--log-driver=none"),
            *(f"--memory={memory}", f"--memory-swap={memory}", f"--cpus={request.cpu_limit}"),
            f"--pids-limit={self._settings.sandbox_pids_limit}",
            *("--ulimit=core=0", "--ulimit=nofile=1024:1024"),
            f"--tmpfs=/workspace:{workspace},mode=1777",
            f"--tmpfs=/tmp:{workspace},mode=1777",
            *proxies,  # The Docker CLI otherwise injects proxies from its config.
            image_id,
        ]

    def _execute(
        self, command: list[str], job: str, deadline: float, should_cancel: Callable[[], bool]
    ) -> tuple[SandboxStatus, bytes, bytes]:
        try:
            process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=_cli_env(),
            )
        except OSError as error:
            raise SandboxInfrastructureError(f"cannot run docker: {error}") from error
        assert process.stdin
        assert process.stdout
        assert process.stderr
        stdout = _CappedReader(process.stdout, _MAX_RESULT_BYTES)
        stderr = _CappedReader(process.stderr, 10_000)
        threading.Thread(target=_feed, args=(process.stdin, job.encode()), daemon=True).start()

        status = SandboxStatus.FINISHED
        expires = time.monotonic() + deadline
        while process.poll() is None:
            if time.monotonic() > expires:
                status = SandboxStatus.TIMED_OUT
            elif should_cancel():
                status = SandboxStatus.CANCELLED
            if status is not SandboxStatus.FINISHED:
                process.kill()  # Detaches the CLI; _remove() kills the container.
                break
            time.sleep(_POLL_SECONDS)
        process.wait()
        return status, stdout.result(), stderr.result()

    def _check_exit(self, name: str, stderr: bytes, *, has_result: bool) -> bool:
        """Return whether the container ran out of memory. Raises if the container
        never started, which is Docker's failure and not the evaluated code's."""
        state = json.loads(_docker("inspect", "--format", "{{json .State}}", name))
        never_started = str(state.get("StartedAt", "")).startswith("0001-")
        if never_started and not has_result:
            message = stderr.decode(errors="replace").strip()[:500]
            raise SandboxInfrastructureError(f"container did not start: {message}")
        return bool(state.get("OOMKilled"))

    def _remove(self, name: str) -> None:
        try:
            _docker("rm", "--force", "--volumes", name)
        except SandboxInfrastructureError as error:
            if "No such container" not in str(error):
                # Not fatal: remove_stale() retries later.
                logger.warning("sandbox container not removed", extra={"error": str(error)})


class _CappedReader:
    """Reads a stream to the end on a thread but keeps only the first bytes, so a
    chatty container cannot exhaust the worker's memory."""

    def __init__(self, stream: IO[bytes], limit: int) -> None:
        self._data = bytearray()
        self._thread = threading.Thread(target=self._read, args=(stream, limit), daemon=True)
        self._thread.start()

    def _read(self, stream: IO[bytes], limit: int) -> None:
        while chunk := stream.read(65_536):
            self._data += chunk[: max(0, limit - len(self._data))]

    def result(self) -> bytes:
        self._thread.join(timeout=5)
        return bytes(self._data)


def _feed(stream: IO[bytes], data: bytes) -> None:
    try:
        with stream:
            stream.write(data)
    except BrokenPipeError:
        pass  # The container exited early; its exit state tells the story.


def _parse_result(stdout: bytes, nonce: str) -> _RunnerResult | None:
    prefix = f"{nonce} ".encode()
    for line in stdout.splitlines():
        if line.startswith(prefix):
            try:
                return _RunnerResult.model_validate_json(line[len(prefix) :])
            except ValidationError:
                return None
    return None


def _cli_env() -> dict[str, str]:
    return {name: os.environ[name] for name in _CLI_ENV_VARS if name in os.environ}


def _docker(*args: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603 - fixed executable, no shell
            ["docker", *args],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=30,
            env=_cli_env(),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SandboxInfrastructureError(f"docker {args[0]} failed: {error}") from error
    if done.returncode != 0:
        raise SandboxInfrastructureError(f"docker {args[0]} failed: {done.stderr.strip()[:500]}")
    return done.stdout


def _parse_docker_time(value: str) -> datetime:
    # Docker prints nanoseconds; datetime accepts at most microseconds.
    return datetime.fromisoformat(value[:19]).replace(tzinfo=UTC)
