"""The benchmark prompt. Rendered once per benchmark and stored, so every run gets
identical input. Change TEMPLATE_VERSION whenever the wording changes."""

from patchmark.models.tasks import BenchmarkTaskVersion
from patchmark.schemas.manifest import TaskDefinition

TEMPLATE_VERSION = "1"

SYSTEM_PROMPT = """\
You are an experienced software engineer fixing an existing codebase.

Reply with one unified diff in a ```diff code block:
- Use `--- a/path` and `+++ b/path` headers with paths relative to the project root.
- Use `/dev/null` as the old path for a new file and as the new path for a deleted file.
- Copy context and removed lines exactly from the source.
- Do not rename files, change file modes or include binary content.

Keep the change focused on the problem. Do not modify tests."""


def render_prompt(version: BenchmarkTaskVersion) -> str:
    """Build the user prompt. Evaluation files and mock patches are deliberately
    not mentioned: models must not see hidden tests or reference solutions."""
    definition = TaskDefinition.model_validate(version.definition)
    sections = [
        f"# Problem\n\n{version.problem_statement.strip()}",
        f"# Expected behavior\n\n{version.expected_behavior.strip()}",
        "# Constraints\n\nOnly change files under: "
        + ", ".join(f"`{path}`" for path in definition.allowed_paths)
        + "\nYour change will be checked with tests you cannot see.",
    ]
    if definition.visible_test_instructions:
        sections.append(f"# Testing\n\n{definition.visible_test_instructions.strip()}")
    files = "\n\n".join(
        f'<file path="{path}">\n{content.rstrip()}\n</file>'
        for path, content in sorted(version.source_files.items())
    )
    sections.append(f"# Source\n\n{files}")
    return "\n\n".join(sections) + "\n"
