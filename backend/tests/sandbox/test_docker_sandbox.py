"""Runs real containers, including test code that actively tries to misbehave."""

import subprocess
import time
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest

from patchmark.core.config import Settings
from patchmark.patches.diff import parse_patch
from patchmark.sandbox.base import (
    SandboxInfrastructureError,
    SandboxRequest,
    SandboxResult,
    SandboxStatus,
    SuiteSpec,
)
from patchmark.sandbox.docker import DockerSandbox

pytestmark = pytest.mark.docker

SETTINGS = Settings(_env_file=None, sandbox_max_output_bytes=2_000)
TEST = "from app import answer\n\ndef test_answer():\n    assert answer() == 2\n"
FIX = (
    "--- a/src/app.py\n+++ b/src/app.py\n@@ -1,2 +1,2 @@\n"
    " def answer():\n-    return 1\n+    return 2\n"
)


def containers() -> list[str]:
    command = ["docker", "ps", "-aq", "--filter", "label=patchmark.run=test"]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.split()


@pytest.fixture(autouse=True)
def _no_container_left_behind() -> Iterator[None]:
    yield
    assert containers() == []


def target(timeout: int = 15) -> list[SuiteSpec]:
    return [SuiteSpec(name="target", command=["pytest", "tests"], timeout_seconds=timeout)]


def run(test_code: str, **overrides: Any) -> SandboxResult:
    options: dict[str, Any] = {
        "environment": "python-3.13",
        "source_files": {"src/app.py": "def answer():\n    return 1\n"},
        "protected_files": {"tests/test_app.py": test_code},
        "patch": None,
        "suites": target(),
        "cpu_limit": 1,
        "memory_mb": 256,
        "label": "test",
    }
    should_cancel = overrides.pop("should_cancel", lambda: False)
    settings = overrides.pop("settings", SETTINGS)
    return DockerSandbox(settings).run(SandboxRequest(**{**options, **overrides}), should_cancel)


def outcomes(result: SandboxResult) -> list[str]:
    assert result.status is SandboxStatus.FINISHED
    return [test.outcome for test in result.suites[0].tests or []]


def test_patch_turns_a_failing_test_green() -> None:
    before = run(TEST)
    assert outcomes(before) == ["failed"]
    assert before.suites[0].exit_code == 1
    after = run(TEST, patch=parse_patch(FIX).serialize())
    assert outcomes(after) == ["passed"]
    assert after.image_id.startswith("sha256:")


def test_patch_that_does_not_apply() -> None:
    patch = parse_patch(FIX.replace("return 1", "return 99")).serialize()
    result = run(TEST, patch=patch)
    assert result.patch_error
    assert result.suites == []


def test_protected_files_win_and_suites_are_isolated() -> None:
    sabotage = (
        "import pathlib\ndef test_write():\n    pathlib.Path('src/app.py').write_text('broken(')\n"
    )
    result = run(
        "",
        source_files={"src/app.py": "x = 1\n", "tests/reg/test_b.py": "def test(): assert 0\n"},
        protected_files={
            "tests/new/test_a.py": sabotage,
            "tests/reg/test_b.py": "import app\ndef test(): assert app.x == 1\n",
        },
        suites=[
            SuiteSpec(name="target", command=["pytest", "tests/new"], timeout_seconds=15),
            SuiteSpec(name="regression", command=["pytest", "tests/reg"], timeout_seconds=15),
        ],
    )
    assert [suite.exit_code for suite in result.suites] == [0, 0]


LOCKDOWN_CHECKS = """
import os, socket
import pytest

def test_unprivileged():
    assert os.getuid() == 10001
    status = dict(l.split(":", 1) for l in open("/proc/self/status") if ":" in l)
    assert int(status["CapEff"], 16) == 0
    assert int(status["CapBnd"], 16) == 0
    assert status["NoNewPrivs"].strip() == "1"

def test_read_only_root():
    for path in ("/x", "/opt/runner/runner.py", "/home/x"):
        with pytest.raises(OSError):
            open(path, "a")

def test_no_network():
    with pytest.raises(OSError):
        socket.create_connection(("1.1.1.1", 53), timeout=2)
    assert "eth0" not in [name for _, name in socket.if_nameindex()]

def test_no_host_access():
    assert not os.path.exists("/var/run/docker.sock")
    assert "/Users" not in open("/proc/mounts").read()
    assert "must-not-leak" not in str(dict(os.environ))

def test_runner_is_out_of_reach():
    for name in ("mem", "environ", "fd/1"):
        with pytest.raises(PermissionError):
            open(f"/proc/{os.getppid()}/{name}", "rb").read(1)
"""


def test_container_is_locked_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-must-not-leak")
    result = run(LOCKDOWN_CHECKS)
    assert outcomes(result) == ["passed"] * 5, result.suites[0].output


def test_infinite_loop_times_out() -> None:
    started = time.monotonic()
    result = run("def test():\n    while True: pass\n", suites=target(timeout=2))
    assert result.suites[0].timed_out
    assert result.suites[0].tests is None
    assert time.monotonic() - started < 15


def test_deadline_holds_when_the_runner_is_frozen() -> None:
    result = run(
        "import os, signal, time\ndef test():\n"
        "    os.kill(os.getppid(), signal.SIGSTOP)\n    time.sleep(60)\n",
        suites=target(timeout=1),
        settings=SETTINGS.model_copy(update={"sandbox_startup_grace_seconds": 4}),
    )
    assert result.status is SandboxStatus.TIMED_OUT


def test_killing_the_runner_is_a_crash_not_a_pass() -> None:
    result = run("import os\ndef test():\n    os.kill(os.getppid(), 9)\n")
    assert result.status is SandboxStatus.CRASHED
    assert result.suites == []


def test_output_is_capped() -> None:
    suite = run("def test():\n    print('x' * 5_000_000)\n    assert 0\n").suites[0]
    assert suite.output_truncated
    assert len(suite.output) <= 2_000
    assert "1 failed" in suite.output  # The end is kept.


def test_memory_limit() -> None:
    assert run("def test():\n    x = bytearray(1_000_000_000)\n", memory_mb=128).oom_killed


def test_process_limit() -> None:
    result = run(
        "import subprocess, pytest\ndef test():\n    with pytest.raises(OSError):\n"
        "        for _ in range(300): subprocess.Popen(['sleep', '30'])\n"
    )
    assert outcomes(result) == ["passed"]


def test_cancellation_stops_the_container() -> None:
    started = time.monotonic()
    result = run(
        "import time\ndef test(): time.sleep(60)\n",
        should_cancel=lambda: time.monotonic() - started > 1.5,
    )
    assert result.status is SandboxStatus.CANCELLED
    assert time.monotonic() - started < 15


def test_missing_image_is_an_infrastructure_error() -> None:
    settings = SETTINGS.model_copy(update={"sandbox_images": {"python-3.13": "patchmark-none:0"}})
    with pytest.raises(SandboxInfrastructureError):
        run(TEST, settings=settings)
    with pytest.raises(SandboxInfrastructureError):
        run(TEST, environment="cobol")


def test_stale_containers_are_removed() -> None:
    image = SETTINGS.sandbox_images["python-3.13"]
    labels = ["--label=patchmark.stale-test=true", "--label=patchmark.run=test"]
    command = ["docker", "run", "-d", *labels, "--entrypoint=sleep", image, "60"]
    subprocess.run(command, check=True, capture_output=True)
    sandbox = DockerSandbox(SETTINGS, label="patchmark.stale-test")
    assert sandbox.remove_stale(timedelta(hours=1)) == 0
    # Negative age: tolerate clock skew between this machine and the Docker VM.
    assert sandbox.remove_stale(timedelta(seconds=-60)) == 1
