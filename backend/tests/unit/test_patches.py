import pytest

from patchmark.patches.diff import (
    PatchMalformedError,
    PatchPolicy,
    PatchRejectedError,
    check_policy,
    extract_diff,
    parse_patch,
)

GOOD = """--- a/src/app.py
+++ b/src/app.py
@@ -1,3 +1,3 @@
 def f():
-    return 1
+    return 2
 # end
"""
POLICY = PatchPolicy(["src"], frozenset({"src/locked.py"}), max_bytes=10_000, max_files=2)


def new_file(path: str) -> str:
    return f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+x = 1\n"


def check(text: str) -> None:
    patch = parse_patch(text)
    check_policy(patch, patch.serialize(), POLICY)


def test_valid_patch_is_canonicalised_and_stable() -> None:
    patch = parse_patch(GOOD)
    assert (patch.lines_added, patch.lines_removed, patch.headers_repaired) == (1, 1, False)
    canonical = patch.serialize()
    assert canonical.startswith("diff --git a/src/app.py b/src/app.py\n")
    assert parse_patch(canonical).serialize() == canonical


@pytest.mark.parametrize("header", ["@@ -1,9 +1,9 @@", "@@ -1,1 +1,1 @@"])
def test_wrong_hunk_counts_are_repaired_and_reported(header: str) -> None:
    patch = parse_patch(GOOD.replace("@@ -1,3 +1,3 @@", header))
    assert patch.headers_repaired
    assert "@@ -1,3 +1,3 @@" in patch.serialize()


def test_multiple_files_and_hunks() -> None:
    patch = parse_patch(GOOD + "@@ -10 +10 @@\n-a\n+b\n" + new_file("src/new.py"))
    assert [f.path for f in patch.files] == ["src/app.py", "src/new.py"]
    assert len(patch.files[0].hunks) == 2


@pytest.mark.parametrize("text", ["", "hello", "@@ -1 +1 @@\n-a\n+b\n", "--- a/x\n+++ b/x\n"])
def test_malformed(text: str) -> None:
    with pytest.raises(PatchMalformedError):
        parse_patch(text)


@pytest.mark.parametrize(
    "path",
    [
        "../etc/passwd",
        "/etc/passwd",
        "src/../../x.py",
        "tests/test_app.py",
        "srcs/app.py",
        "src/locked.py",
        "src/conftest.py",
        "src/evil.pth",
        "src/.git/config",
    ],
)
def test_forbidden_paths(path: str) -> None:
    with pytest.raises(PatchRejectedError):
        check(new_file(path))


@pytest.mark.parametrize(
    "prefix",
    [
        "new file mode 120000\n",
        "old mode 100644\nnew mode 100755\n",
        "rename from src/a.py\nrename to src/b.py\n",
        "GIT binary patch\n",
    ],
)
def test_unsupported_operations(prefix: str) -> None:
    with pytest.raises(PatchRejectedError):
        check("diff --git a/src/app.py b/src/app.py\n" + prefix + GOOD)


def test_limits() -> None:
    with pytest.raises(PatchRejectedError, match="more than 2 files"):
        check("".join(new_file(f"src/{i}.py") for i in range(3)))
    with pytest.raises(PatchRejectedError, match="larger than"):
        check(new_file("src/big.py").replace("x = 1", "x" * 20_000))
    with pytest.raises(PatchRejectedError, match="more than once"):
        check(GOOD + GOOD)


def test_extract_diff() -> None:
    assert extract_diff(f"Here you go:\n```diff\n{GOOD}```\nDone.") == GOOD
    assert extract_diff(f"Sure.\n{GOOD}") == GOOD
    assert extract_diff("I cannot help with that.") is None
