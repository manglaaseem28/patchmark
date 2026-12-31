import { Box, Stack, Typography } from "@mui/material";
import type { TestCase } from "../lib/report";
import { Code } from "./Code";
import { Empty } from "./Page";
import { Mark } from "./Runs";

const SUITES = {
  fix: "Does the patch fix the problem?",
  regression: "Does everything else still work?",
};

export function Tests({ tests }: { tests: TestCase[] }) {
  if (tests.length === 0) return <Empty>No tests ran.</Empty>;
  const suites = Map.groupBy(tests, (test) => test.suite);
  return [...suites].map(([suite, cases]) => (
    <Box key={suite} component="section" sx={{ "& + &": { mt: 3 } }}>
      <Typography variant="h3" sx={{ mb: 1 }}>
        {SUITES[suite]}
      </Typography>
      <Stack component="ul" sx={{ gap: 1, m: 0, p: 0, listStyle: "none" }}>
        {/* What failed is what people look for. */}
        {cases
          .toSorted((a, b) => Number(a.passed) - Number(b.passed))
          .map((test) => (
            <Stack key={test.name} component="li" direction="row" sx={{ gap: 1.5 }}>
              <Mark state={test.passed ? "passed" : "failed"} size={18} />
              <Box sx={{ minWidth: 0, flex: 1 }}>
                <Typography variant="body2" sx={{ overflowWrap: "anywhere" }}>
                  <code>{test.name}</code>
                </Typography>
                {test.message && (
                  <Box
                    component="details"
                    sx={{
                      fontSize: 13,
                      color: "text.secondary",
                      "& summary": { cursor: "pointer" },
                    }}
                  >
                    <summary>Why it failed</summary>
                    <Code text={test.message} />
                  </Box>
                )}
              </Box>
            </Stack>
          ))}
      </Stack>
    </Box>
  ));
}
