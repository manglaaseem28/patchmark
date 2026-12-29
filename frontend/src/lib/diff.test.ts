import { expect, test } from "vitest";
import { parseDiff } from "./diff";

test("numbers the lines of both sides and counts changes", () => {
  const [file] = parseDiff(
    "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n" +
      "@@ -10,3 +10,4 @@ def f():\n keep\n-old\n+new\n+more\n last\n",
  );
  expect(file).toMatchObject({ path: "src/a.py", added: 2, removed: 1 });
  expect(file?.lines.map(({ kind, before, after }) => [kind, before, after])).toEqual([
    ["hunk", undefined, undefined],
    ["context", 10, 10],
    ["del", 11, undefined],
    ["add", undefined, 11],
    ["add", undefined, 12],
    ["context", 12, 13],
  ]);
});

test("changed lines that look like file headers stay in their file", () => {
  const files = parseDiff("--- a/q.sql\n+++ b/q.sql\n@@ -1 +1 @@\n--- old note\n+++ new note\n");
  expect(files).toHaveLength(1);
  expect(files[0]?.lines.slice(1)).toEqual([
    { kind: "del", text: "-- old note", before: 1 },
    { kind: "add", text: "++ new note", after: 1 },
  ]);
});

test("names new and deleted files", () => {
  const patch =
    "--- /dev/null\n+++ b/new.py\n@@ -0,0 +1 @@\n+x\n\\ No newline at end of file\n" +
    "--- a/gone.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n";
  expect(parseDiff(patch).map((file) => file.path)).toEqual(["new.py", "gone.py"]);
});

test("text without a patch has no files", () => {
  expect(parseDiff("I could not solve this.")).toEqual([]);
});
