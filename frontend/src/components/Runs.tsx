import { Box, Stack, Tooltip, Typography } from "@mui/material";
import { Link } from "react-router";
import type { Run } from "../api/queries";
import { duration, tokens, usd, words } from "../lib/format";
import { OUTCOMES, type RunState, STATES, stateOf } from "../lib/outcome";

const ORDER: RunState[] = ["passed", "failed", "excluded", "open"];

function look(state: RunState) {
  return state === "open"
    ? { boxShadow: "inset 0 0 0 1px var(--mui-palette-data-axis)" }
    : { bgcolor: `data.${state}`, color: "#fff" };
}

export function Mark({ state, size = 24 }: { state: RunState; size?: number }) {
  return (
    <Box
      component="span"
      aria-hidden
      sx={{
        display: "inline-grid",
        placeItems: "center",
        flex: "none",
        width: size,
        height: size,
        borderRadius: size > 30 ? 1 : 0.625,
        fontSize: size * 0.54,
        fontWeight: 700,
        lineHeight: 1,
        ...look(state),
      }}
    >
      {STATES[state].glyph}
    </Box>
  );
}

/** One square per run. Each opens its run. */
export function RunSquares({ runs }: { runs: Run[] }) {
  return (
    <Stack direction="row" sx={{ flexWrap: "wrap", gap: "3px" }}>
      {runs.map((run) => (
        <Tooltip key={run.id} title={describe(run)}>
          <Box
            component={Link}
            to={`/runs/${run.id}`}
            aria-label={`${run.configuration_name}, run ${run.run_index}: ${titleOf(run)}`}
            sx={{
              display: "inline-flex",
              borderRadius: 0.625,
              textDecoration: "none",
              color: "inherit",
              "&:hover": { filter: "brightness(1.12)" },
            }}
          >
            <Mark state={stateOf(run)} />
          </Box>
        </Tooltip>
      ))}
    </Stack>
  );
}

export function titleOf(run: Run): string {
  return run.outcome ? OUTCOMES[run.outcome].label : words(run.status);
}

function describe(run: Run): string {
  const lines = [titleOf(run), `Run ${run.run_index}`];
  if (run.outcome) {
    if (run.tests_total !== null) lines.push(`Tests: ${run.tests_passed} of ${run.tests_total}`);
    if (run.latency_ms !== null) lines.push(`Latency: ${duration(run.latency_ms)}`);
    lines.push(`Tokens: ${tokens(run.total_tokens)}`, `Cost: ${usd(run.estimated_cost_usd)}`);
  }
  return lines.join("\n");
}

export function Legend({ states }: { states: Iterable<RunState> }) {
  const shown = new Set(states);
  return (
    <Stack direction="row" sx={{ flexWrap: "wrap", gap: "6px 20px", mt: 2 }}>
      {ORDER.filter((state) => shown.has(state)).map((state) => (
        <Stack key={state} direction="row" sx={{ alignItems: "center", gap: 1 }}>
          <Mark state={state} size={18} />
          <Typography variant="body2">{STATES[state].label}</Typography>
        </Stack>
      ))}
    </Stack>
  );
}

/** A benchmark's runs as one bar. */
export function OutcomeBar({ counts }: { counts: Record<RunState, number> }) {
  const parts = ORDER.filter((state) => counts[state] > 0);
  const text = parts.map((state) => `${counts[state]} ${STATE_WORDS[state]}`).join(", ");
  return (
    <Tooltip title={text}>
      <Stack
        direction="row"
        role="img"
        aria-label={text}
        sx={{ gap: "2px", height: 10, minWidth: 90 }}
      >
        {parts.map((state) => (
          <Box key={state} sx={{ flex: counts[state], borderRadius: 0.375, ...look(state) }} />
        ))}
      </Stack>
    </Tooltip>
  );
}

const STATE_WORDS: Record<RunState, string> = {
  passed: "passed",
  failed: "failed",
  excluded: "not counted",
  open: "not finished",
};
