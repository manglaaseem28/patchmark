from typing import Any

import pytest
from pydantic import ValidationError

from patchmark.schemas.manifest import TaskVersionContent


def content(**overrides: Any) -> TaskVersionContent:
    data: dict[str, Any] = {
        "allowed_paths": ["src/"],
        "evaluation": {"command": ["pytest", "tests/"]},
        "problem_statement": "Fix it",
        "expected_behavior": "Fixed",
        "source_files": {"src/app.py": "x = 1\n"},
        "evaluation_files": {"tests/test_app.py": "def test(): pass\n"},
    }
    return TaskVersionContent(**{**data, **overrides})


def test_valid_content_is_normalised() -> None:
    task = content()
    assert task.allowed_paths == ["src"]
    assert task.evaluation.command == ["pytest", "tests"]


@pytest.mark.parametrize(
    "command",
    [
        [],
        ["bash", "-c", "id"],
        ["pytest"],
        ["pytest", "-p", "evil", "tests"],
        ["pytest", "/etc"],
        ["pytest", "../x"],
        ["pytest", "missing"],
    ],
)
def test_commands_are_allowlisted(command: list[str]) -> None:
    with pytest.raises(ValidationError):
        content(evaluation={"command": command})


@pytest.mark.parametrize(
    "overrides",
    [
        {"allowed_paths": ["tests"]},
        {"allowed_paths": ["../x"]},
        {"source_files": {}},
        {"source_files": {"/abs.py": ""}},
        {"source_files": {"src": "", "src/app.py": ""}},
        {"evaluation": {"command": ["pytest", "tests"], "timeout_seconds": 0}},
        {"unknown": 1},
    ],
)
def test_invalid_content(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        content(**overrides)


def test_checksum_covers_content_but_not_provenance() -> None:
    assert content().checksum() == content(source_reference="abc").checksum()
    assert content().checksum() != content(problem_statement="Other").checksum()
