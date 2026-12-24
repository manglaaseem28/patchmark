"""Every built-in task must detect a wrong fix and accept the reference fix."""

from pathlib import Path

import pytest

from patchmark.core.config import Settings
from patchmark.sandbox.docker import DockerSandbox
from patchmark.services.seed import task_directories
from patchmark.services.verification import verify_bundle

SETTINGS = Settings(_env_file=None)


@pytest.mark.docker
@pytest.mark.parametrize("path", task_directories(SETTINGS.benchmarks_dir), ids=lambda p: p.name)
def test_task_measures_what_it_claims(path: Path) -> None:
    _, checks = verify_bundle(DockerSandbox(SETTINGS), SETTINGS, path)
    assert len(checks) == 4
    assert [check for check in checks if not check.passed] == []
