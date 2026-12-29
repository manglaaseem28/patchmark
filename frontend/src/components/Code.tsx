import { Box, Typography } from "@mui/material";
import { type DiffLine, parseDiff } from "../lib/diff";
import { plural } from "../lib/format";
import { MONO } from "../theme";

const FRAME = {
  m: 0,
  overflow: "auto",
  bgcolor: "data.code",
  border: 1,
  borderColor: "divider",
  borderRadius: 1,
  fontFamily: MONO,
  fontSize: 12.5,
  lineHeight: 1.6,
};
const GUTTER = {
  px: 1,
  textAlign: "right",
  color: "text.secondary",
  userSelect: "none",
  fontVariantNumeric: "tabular-nums",
  verticalAlign: "top",
  width: "1%",
};
const BACKGROUND: Partial<Record<DiffLine["kind"], string>> = {
  add: "data.added",
  del: "data.removed",
};
const SIGN: Partial<Record<DiffLine["kind"], string>> = { add: "+", del: "−" };

/** Plain text of any origin: a model's answer, a log or a source file. */
export function Code({ text, numbered = false }: { text: string; numbered?: boolean }) {
  const lines = text.replace(/\n$/, "").split("\n");
  if (!numbered) {
    return (
      <Box
        component="pre"
        // The content scrolls, so the keyboard must be able to reach it.
        tabIndex={0}
        sx={{ ...FRAME, p: 1.75, maxHeight: 560, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
      >
        {text}
      </Box>
    );
  }
  return (
    <Box tabIndex={0} sx={{ ...FRAME, py: 1, maxHeight: 760 }}>
      <Box component="table" sx={{ borderCollapse: "collapse", width: "100%" }}>
        <tbody>
          {lines.map((line, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: the line number is the identity
            <tr key={index}>
              <Box component="td" sx={GUTTER}>
                {index + 1}
              </Box>
              <Box component="td" sx={{ whiteSpace: "pre", pr: 2, pl: 1 }}>
                {line}
              </Box>
            </tr>
          ))}
        </tbody>
      </Box>
    </Box>
  );
}

export function Diff({ patch }: { patch: string }) {
  const files = parseDiff(patch);
  if (files.length === 0) return <Code text={patch} />;
  return files.map((file) => (
    <Box key={file.path} component="section" aria-label={file.path} sx={{ mb: 2 }}>
      <Typography component="h3" variant="body2" sx={{ mb: 0.75 }}>
        <code>{file.path}</code>{" "}
        <Typography component="span" variant="body2" color="textSecondary">
          {plural(file.added, "line")} added, {file.removed} removed
        </Typography>
      </Typography>
      <Box tabIndex={0} sx={FRAME}>
        <Box component="table" sx={{ borderCollapse: "collapse", width: "100%" }}>
          <tbody>
            {file.lines.map((line, index) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: a patch never changes
              <Box component="tr" key={index} sx={{ bgcolor: BACKGROUND[line.kind] }}>
                <Box component="td" sx={GUTTER}>
                  {line.before}
                </Box>
                <Box component="td" sx={GUTTER}>
                  {line.after}
                </Box>
                <Box component="td" sx={{ ...GUTTER, px: 0.5 }}>
                  {SIGN[line.kind]}
                </Box>
                <Box
                  component="td"
                  sx={{
                    whiteSpace: "pre",
                    pr: 2,
                    color: line.kind === "hunk" || line.kind === "note" ? "text.secondary" : null,
                  }}
                >
                  {line.text}
                </Box>
              </Box>
            ))}
          </tbody>
        </Box>
      </Box>
    </Box>
  ));
}
