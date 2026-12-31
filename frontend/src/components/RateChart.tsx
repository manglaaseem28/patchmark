import { Box, Tooltip, Typography } from "@mui/material";
import type { Schemas } from "../api/client";
import { percent } from "../lib/format";

export type RateRow = {
  name: string;
  detail: string | null;
  /** How often it happened, out of the rate's sample size. */
  count: number;
  rate: Schemas["MetricValue"];
};

/** What the share means. Blue is for passed tests only, so a preference is neutral. */
const MEANINGS = {
  passed: { word: "passed", unit: "runs", dot: "data.passed", range: "data.range" },
  preferred: { word: "preferred", unit: "judgements", dot: "text.primary", range: "data.axis" },
};
type Meaning = keyof typeof MEANINGS;

const TICKS = [0, 25, 50, 75, 100];

export const RATE_EXPLANATION =
  "The dot is the share of runs that passed every hidden test. The line is the 95% range: where two lines overlap, these runs do not show which model is better.";

/** One row per model: a dot for the measured share, a line for its 95% range. */
export function RateChart({ rows, meaning = "passed" }: { rows: RateRow[]; meaning?: Meaning }) {
  return (
    <Box
      sx={{
        display: "grid",
        gridTemplateColumns: {
          xs: "minmax(0, 1fr) auto",
          sm: "minmax(150px, max-content) minmax(140px, 1fr) max-content max-content",
        },
        columnGap: 2.5,
        alignItems: "center",
      }}
    >
      {rows.map((row) => (
        <Row key={row.name} {...row} meaning={meaning} />
      ))}
      <Box aria-hidden sx={{ display: { xs: "none", sm: "block" } }} />
      <Box
        aria-hidden
        sx={{ position: "relative", height: 22, mx: 1, gridColumn: { xs: "1 / -1", sm: "auto" } }}
      >
        {TICKS.map((tick) => (
          <Typography
            key={tick}
            variant="body2"
            color="textSecondary"
            sx={{ position: "absolute", left: `${tick}%`, transform: "translateX(-50%)" }}
          >
            {tick}%
          </Typography>
        ))}
      </Box>
    </Box>
  );
}

function Row({ name, detail, count, rate, meaning }: RateRow & { meaning: Meaning }) {
  const { value, low, high, sample_size } = rate;
  const { word, unit, dot, range } = MEANINGS[meaning];
  return (
    <Box
      sx={{
        display: { xs: "grid", sm: "contents" },
        gridColumn: "1 / -1",
        gridTemplateColumns: "minmax(0, 1fr) auto",
        columnGap: 2,
        alignItems: "center",
      }}
    >
      <Box sx={{ py: 1, maxWidth: { sm: 300 } }}>
        <Typography sx={{ fontWeight: 600, overflowWrap: "anywhere" }}>{name}</Typography>
        {detail && (
          <Typography variant="body2" color="textSecondary">
            {detail}
          </Typography>
        )}
      </Box>
      <Box
        sx={{
          position: "relative",
          alignSelf: "stretch",
          minHeight: { xs: 34, sm: 60 },
          mx: 1,
          order: { xs: 1, sm: 0 },
          gridColumn: { xs: "1 / -1", sm: "auto" },
        }}
      >
        {TICKS.map((tick) => (
          <Box
            key={tick}
            sx={{
              position: "absolute",
              insetBlock: 0,
              left: `${tick}%`,
              width: "1px",
              bgcolor: tick === 0 ? "data.axis" : "data.grid",
            }}
          />
        ))}
        {value !== null && low != null && high != null && (
          <Tooltip
            title={`${percent(value)} ${word} (${count} of ${sample_size})\n95% range: ${percent(low)} to ${percent(high)}`}
          >
            <Box
              role="img"
              tabIndex={0}
              aria-label={`${name}: ${percent(value)} ${word}, 95% range ${percent(low)} to ${percent(high)}`}
              sx={{ position: "absolute", inset: 0, borderRadius: 1 }}
            >
              <Box
                sx={{
                  position: "absolute",
                  top: "calc(50% - 2px)",
                  left: `${low * 100}%`,
                  width: `${(high - low) * 100}%`,
                  height: 4,
                  borderRadius: 1,
                  bgcolor: range,
                }}
              />
              <Box
                sx={{
                  position: "absolute",
                  top: "calc(50% - 7px)",
                  left: `calc(${value * 100}% - 7px)`,
                  width: 14,
                  height: 14,
                  borderRadius: "50%",
                  bgcolor: dot,
                  boxShadow: "0 0 0 2px var(--mui-palette-background-paper)",
                }}
              />
            </Box>
          </Tooltip>
        )}
      </Box>
      <Typography sx={{ fontWeight: 600, fontSize: 17, textAlign: "right" }}>
        {value === null ? "–" : percent(value)}
      </Typography>
      <Typography
        variant="body2"
        color="textSecondary"
        sx={{ display: { xs: "none", sm: "block" }, fontVariantNumeric: "tabular-nums" }}
      >
        {sample_size ? `${count} of ${sample_size} ${unit}` : "no result yet"}
      </Typography>
    </Box>
  );
}
