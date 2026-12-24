"""Unified diff parsing, policy validation and canonical serialisation.

The canonical diff produced here is the only one that is ever applied, so what
was validated is exactly what runs (ADR 0005).
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from patchmark.schemas.manifest import ALWAYS_PROTECTED_NAMES, is_within, normalize_path

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")
_FENCE = re.compile(r"^```(?:diff|patch)[^\n]*\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)
_UNSUPPORTED = ("rename ", "copy ", "similarity index", "dissimilarity index", "old mode")
_REGULAR_FILE_MODE = "100644"
_DEV_NULL = "/dev/null"


class PatchMalformedError(ValueError):
    """The text is not a unified diff we can interpret."""


class PatchRejectedError(ValueError):
    """The diff is readable but does something the task does not allow."""


@dataclass
class Hunk:
    old_start: int
    new_start: int
    section: str
    lines: list[str]

    @property
    def old_count(self) -> int:
        return sum(line[0] in " -" for line in self.lines)

    @property
    def new_count(self) -> int:
        return sum(line[0] in " +" for line in self.lines)


@dataclass
class FilePatch:
    old_path: str | None  # None when the file is created
    new_path: str | None  # None when the file is deleted
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def path(self) -> str:
        path = self.new_path or self.old_path
        assert path is not None
        return path


@dataclass
class Patch:
    files: list[FilePatch]
    headers_repaired: bool = False

    @property
    def lines_added(self) -> int:
        return self._count("+")

    @property
    def lines_removed(self) -> int:
        return self._count("-")

    def _count(self, marker: str) -> int:
        return sum(line[0] == marker for f in self.files for h in f.hunks for line in h.lines)

    def serialize(self) -> str:
        return "".join(f"{line}\n" for line in self._serialized_lines())

    def _serialized_lines(self) -> Iterator[str]:
        for file in self.files:
            yield f"diff --git a/{file.path} b/{file.path}"
            if file.old_path is None:
                yield f"new file mode {_REGULAR_FILE_MODE}"
            if file.new_path is None:
                yield f"deleted file mode {_REGULAR_FILE_MODE}"
            yield f"--- a/{file.old_path}" if file.old_path else f"--- {_DEV_NULL}"
            yield f"+++ b/{file.new_path}" if file.new_path else f"+++ {_DEV_NULL}"
            for hunk in file.hunks:
                yield (
                    f"@@ -{hunk.old_start},{hunk.old_count}"
                    f" +{hunk.new_start},{hunk.new_count} @@{hunk.section}"
                )
                yield from hunk.lines


def extract_diff(response: str) -> str | None:
    """Find the diff in a model response: fenced diff blocks, else a bare diff."""
    text = response.replace("\r\n", "\n")
    if blocks := _FENCE.findall(text):
        return "".join(blocks)
    match = re.search(r"^(diff --git |--- \S)", text, re.MULTILINE)
    return text[match.start() :] if match else None


def parse_patch(text: str) -> Patch:
    parser = _Parser(text.replace("\r\n", "\n").split("\n"))
    patch = parser.parse()
    if not patch.files:
        raise PatchMalformedError("no file changes found")
    return patch


class _Parser:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines
        self._pos = 0
        self._repaired = False

    def parse(self) -> Patch:
        files: list[FilePatch] = []
        while self._pos < len(self._lines):
            line = self._lines[self._pos]
            if self._at_file_header(self._pos):
                files.append(self._parse_file())
            elif line.startswith("@@"):
                raise PatchMalformedError(f"line {self._pos + 1}: hunk without a file header")
            else:
                self._check_metadata(line)
                self._pos += 1
        return Patch(files, headers_repaired=self._repaired)

    def _check_metadata(self, line: str) -> None:
        if line.startswith(("GIT binary patch", "Binary files ")):
            raise PatchRejectedError("binary changes are not allowed")
        if line.startswith(_UNSUPPORTED):
            raise PatchRejectedError(f"renames, copies and mode changes are not allowed: {line}")
        if line.startswith(("new file mode ", "deleted file mode ", "new mode ")):
            mode = line.rsplit(" ", 1)[1]
            if line.startswith("new mode ") or mode not in (_REGULAR_FILE_MODE, "100755"):
                raise PatchRejectedError(f"only regular files are allowed: {line}")

    def _at_file_header(self, pos: int) -> bool:
        following = self._lines[pos : pos + 2]
        return (
            len(following) == 2
            and following[0].startswith("--- ")
            and following[1].startswith("+++ ")
        )

    def _parse_file(self) -> FilePatch:
        old_path = _header_path(self._lines[self._pos], "a/")
        new_path = _header_path(self._lines[self._pos + 1], "b/")
        self._pos += 2
        if old_path is None and new_path is None:
            raise PatchMalformedError("both sides of a file change are /dev/null")
        if old_path and new_path and old_path != new_path:
            raise PatchRejectedError(f"renames are not allowed: {old_path} -> {new_path}")
        file = FilePatch(old_path, new_path)
        while self._pos < len(self._lines) and self._lines[self._pos].startswith("@@"):
            file.hunks.append(self._parse_hunk())
        if not file.hunks:
            raise PatchMalformedError(f"no hunks for {file.path}")
        return file

    def _parse_hunk(self) -> Hunk:
        header = self._lines[self._pos]
        match = _HUNK.match(header)
        if not match:
            raise PatchMalformedError(f"line {self._pos + 1}: invalid hunk header")
        old_start, old_count, new_start, new_count, section = match.groups()
        expected = (int(old_count or 1), int(new_count or 1))
        self._pos += 1

        body = self._read_counted(*expected)
        if body is None:
            body = self._read_until_boundary()
            self._repaired = True
        if not any(line[0] in "+-" for line in body):
            raise PatchMalformedError(f"hunk without changes: {header}")
        return Hunk(int(old_start), int(new_start), section, body)

    def _read_counted(self, old: int, new: int) -> list[str] | None:
        """Read exactly as many lines as the header promises. Returns None, without
        moving, when the header does not match what follows."""
        pos, body = self._pos, []
        while old > 0 or new > 0:
            line = self._lines[pos] if pos < len(self._lines) else None
            if line is None or (line and line[0] not in " +-\\"):
                return None
            line = line or " "  # Editors and models often strip blank context lines.
            old -= line[0] in " -"
            new -= line[0] in " +"
            if old < 0 or new < 0:
                return None
            body.append(line)
            pos += 1
        if pos < len(self._lines) and self._lines[pos].startswith("\\"):
            body.append(self._lines[pos])
            pos += 1
        # Leftover body lines mean the header count was too small.
        leftover = pos < len(self._lines) and self._lines[pos][:1] in (" ", "+", "-")
        if leftover and not self._at_file_header(pos):
            return None
        self._pos = pos
        return body

    def _read_until_boundary(self) -> list[str]:
        body: list[str] = []
        while self._pos < len(self._lines) and not self._at_file_header(self._pos):
            line = self._lines[self._pos]
            if line and line[0] not in " +-\\":
                break
            body.append(line or " ")
            self._pos += 1
        while body and body[-1] == " ":  # Blank lines after the hunk, not context.
            body.pop()
        return body


def _header_path(line: str, prefix: str) -> str | None:
    raw = line[4:].split("\t", 1)[0].strip()
    if raw == _DEV_NULL:
        return None
    if raw.startswith("/") or ".." in raw.split("/"):
        raise PatchRejectedError(f"path escapes the workspace: {raw!r}")
    try:
        return normalize_path(raw.removeprefix(prefix))
    except ValueError as error:
        raise PatchRejectedError(str(error)) from error


@dataclass(frozen=True)
class PatchPolicy:
    allowed_paths: Sequence[str]
    protected_paths: frozenset[str]
    max_bytes: int
    max_files: int


def check_policy(patch: Patch, text: str, policy: PatchPolicy) -> None:
    """Raise PatchRejectedError if the patch does something the task forbids."""
    if len(text.encode()) > policy.max_bytes:
        raise PatchRejectedError(f"patch is larger than {policy.max_bytes} bytes")
    if len(patch.files) > policy.max_files:
        raise PatchRejectedError(f"patch changes more than {policy.max_files} files")
    paths = [file.path for file in patch.files]
    if len(set(paths)) != len(paths):
        raise PatchRejectedError("patch changes the same file more than once")
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        if path in policy.protected_paths or name in ALWAYS_PROTECTED_NAMES:
            raise PatchRejectedError(f"{path} is protected")
        if name.endswith(".pth"):
            raise PatchRejectedError(f"{path} is protected")
        if not any(is_within(path, allowed) for allowed in policy.allowed_paths):
            raise PatchRejectedError(f"{path} is outside the allowed paths")
    if "\0" in text:
        raise PatchRejectedError("binary content is not allowed")
