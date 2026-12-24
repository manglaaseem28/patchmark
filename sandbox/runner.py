"""Runs inside the sandbox container. Standard library only.

Reads one JSON job from stdin and prints one result line prefixed with the job's
nonce. Each suite gets a fresh workspace, and protected files are written after
the patch, so a patch cannot influence the tests that judge it.
"""

import ctypes
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PR_SET_DUMPABLE = 4
MAX_TESTS = 2_000
MAX_MESSAGE = 2_000


def main() -> None:
    # Tests run as the same user. Without this they could read the nonce through
    # /proc and print a forged result line to this process's stdout.
    ctypes.CDLL(None, use_errno=True).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0)
    job = json.load(sys.stdin)
    result = {"patch_error": None, "suites": []}
    for suite in job["suites"]:
        workspace = Path(tempfile.mkdtemp(prefix="run-", dir="/workspace"))
        write_files(workspace, job["source_files"])
        if job["patch"]:
            result["patch_error"] = apply_patch(workspace, job["patch"])
            if result["patch_error"]:
                break
        write_files(workspace, job["protected_files"])
        result["suites"].append(run_suite(workspace, suite, job["max_output_bytes"]))
    result["oom_killed"] = oom_kills() > 0
    print(f"{job['nonce']} {json.dumps(result)}", flush=True)


def write_files(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def apply_patch(workspace: Path, patch: str) -> str | None:
    done = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", "-"],
        cwd=workspace,
        input=patch.encode(),
        capture_output=True,
        env={"PATH": os.environ["PATH"], "HOME": "/tmp"},
    )
    if done.returncode == 0:
        return None
    return done.stderr.decode(errors="replace")[:MAX_MESSAGE] or "git apply failed"


def run_suite(workspace: Path, suite: dict, max_output: int) -> dict:
    results_dir = Path(tempfile.mkdtemp(prefix="results-", dir="/tmp"))
    report = results_dir / "junit.xml"
    args = suite["command"][1:]
    command = [sys.executable, "-P", "-m", "pytest", "-c", "/opt/runner/pytest.ini"]
    command += [f"--rootdir={workspace}", f"--junitxml={report}", *args]
    started = time.monotonic()
    process = subprocess.Popen(
        command,
        cwd=workspace,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env={
            "PATH": os.environ["PATH"],
            "HOME": "/tmp",
            "LANG": "C.UTF-8",
            "PYTHONPATH": str(workspace / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONHASHSEED": "0",
        },
    )
    output = OutputTail(process.stdout, max_output)
    timed_out = False
    try:
        process.wait(timeout=suite["timeout_seconds"])
    except subprocess.TimeoutExpired:
        timed_out = True
    kill_everything_else()
    process.wait()
    duration_ms = round((time.monotonic() - started) * 1000)
    text, truncated = output.finish()
    return {
        "name": suite["name"],
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "duration_ms": duration_ms,
        "output": text,
        "output_truncated": truncated,
        "tests": None if timed_out else read_junit(report),
    }


def kill_everything_else() -> None:
    """Kill every process this user owns except this one and init (tini), including
    any that escaped into their own session."""
    try:
        os.kill(-1, signal.SIGKILL)
    except ProcessLookupError:
        pass


class OutputTail:
    """Drains a pipe, keeping only the last bytes. Pytest's summary is at the end."""

    def __init__(self, stream, limit: int) -> None:
        self._stream, self._limit = stream, limit
        self._data, self._total = b"", 0
        self._thread = threading.Thread(target=self._drain, daemon=True)
        self._thread.start()

    def _drain(self) -> None:
        while chunk := self._stream.read1(65_536):
            self._total += len(chunk)
            self._data = (self._data + chunk)[-self._limit :]

    def finish(self) -> tuple[str, bool]:
        self._thread.join(timeout=5)
        return self._data.decode(errors="replace"), self._total > self._limit


def read_junit(path: Path) -> list[dict] | None:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    tests = []
    for case in list(root.iter("testcase"))[:MAX_TESTS]:
        outcome, message = "passed", ""
        for tag, name in (("failure", "failed"), ("error", "error"), ("skipped", "skipped")):
            node = case.find(tag)
            if node is not None:
                outcome, message = name, node.get("message") or ""
                break
        tests.append(
            {
                "name": f"{case.get('classname', '')}::{case.get('name', '')}"[:300],
                "outcome": outcome,
                "duration_ms": round(float(case.get("time") or 0) * 1000),
                "message": message[:MAX_MESSAGE],
            }
        )
    return tests


def oom_kills() -> int:
    try:
        events = Path("/sys/fs/cgroup/memory.events").read_text()
    except OSError:
        return 0
    return next((int(v) for k, v in map(str.split, events.splitlines()) if k == "oom_kill"), 0)


if __name__ == "__main__":
    main()
