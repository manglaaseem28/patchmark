export type DiffLine = {
  kind: "add" | "del" | "context" | "hunk" | "note";
  text: string;
  before?: number;
  after?: number;
};

export type FileDiff = { path: string; added: number; removed: number; lines: DiffLine[] };

const HUNK = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/;

/** Splits a unified diff into files. Patchmark has already validated and rewritten it. */
export function parseDiff(patch: string): FileDiff[] {
  const files: FileDiff[] = [];
  let file: FileDiff | undefined;
  let source = "";
  // Lines left in the hunk. A removed "-- x" looks like a file header without this count.
  let [beforeLeft, afterLeft, before, after] = [0, 0, 0, 0];

  for (const line of patch.split("\n")) {
    if (file && (beforeLeft > 0 || afterLeft > 0)) {
      const text = line.slice(1);
      if (line.startsWith("+")) {
        file.lines.push({ kind: "add", text, after: after++ });
        file.added++;
        afterLeft--;
      } else if (line.startsWith("-")) {
        file.lines.push({ kind: "del", text, before: before++ });
        file.removed++;
        beforeLeft--;
      } else if (line.startsWith("\\")) {
        file.lines.push({ kind: "note", text: line });
      } else {
        file.lines.push({ kind: "context", text, before: before++, after: after++ });
        beforeLeft--;
        afterLeft--;
      }
      continue;
    }
    if (line.startsWith("--- ")) {
      source = pathOf(line);
    } else if (line.startsWith("+++ ")) {
      const target = pathOf(line);
      file = { path: target === "/dev/null" ? source : target, added: 0, removed: 0, lines: [] };
      files.push(file);
    } else if (line.startsWith("\\")) {
      file?.lines.push({ kind: "note", text: line });
    } else {
      const hunk = HUNK.exec(line);
      if (!hunk) continue;
      [before, beforeLeft] = [Number(hunk[1]), Number(hunk[2] ?? 1)];
      [after, afterLeft] = [Number(hunk[3]), Number(hunk[4] ?? 1)];
      file?.lines.push({ kind: "hunk", text: line });
    }
  }
  return files;
}

function pathOf(header: string): string {
  return (header.slice(4).split("\t")[0] ?? "").replace(/^[ab]\//, "");
}
