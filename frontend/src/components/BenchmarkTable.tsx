import {
  Box,
  Chip,
  Skeleton,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { type Benchmark, type BenchmarkStatus, queries } from "../api/queries";
import { plural, words } from "../lib/format";
import { countStates, type RunState } from "../lib/outcome";
import { OutcomeBar } from "./Runs";
import { Time, To } from "./Text";

export function StatusChip({ status }: { status: BenchmarkStatus }) {
  return (
    <Chip
      size="small"
      label={words(status)}
      variant={status === "completed" ? "filled" : "outlined"}
      sx={{ fontWeight: 600 }}
    />
  );
}

export function BenchmarkTable({ benchmarks }: { benchmarks: Benchmark[] }) {
  return (
    <TableContainer>
      <Table>
        <TableHead>
          <TableRow>
            <TableCell sx={{ pl: 0 }}>Benchmark</TableCell>
            <TableCell>Models</TableCell>
            <TableCell sx={{ width: "24%" }}>Runs</TableCell>
            <TableCell>Status</TableCell>
            <TableCell sx={{ pr: 0 }}>Started</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {benchmarks.map((benchmark) => (
            <Row key={benchmark.id} benchmark={benchmark} />
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

function Row({ benchmark }: { benchmark: Benchmark }) {
  const { data: summary } = useQuery(queries.summary(benchmark));
  const counts: Record<RunState, number> = { passed: 0, failed: 0, excluded: 0, open: 0 };
  for (const model of summary?.models ?? []) {
    const states = countStates(model);
    for (const state of Object.keys(counts) as RunState[]) counts[state] += states[state];
  }
  return (
    <TableRow>
      <TableCell sx={{ pl: 0, minWidth: { xs: 160, sm: 220 } }}>
        <To to={`/benchmarks/${benchmark.id}`}>{benchmark.name}</To>
      </TableCell>
      <TableCell sx={{ minWidth: 150 }}>
        {summary?.models.map((model) => model.configuration_name).join(", ")}
      </TableCell>
      <TableCell>
        {summary ? <OutcomeBar counts={counts} /> : <Skeleton variant="rounded" height={10} />}
        <Typography variant="body2" color="textSecondary" sx={{ mt: 0.5, whiteSpace: "nowrap" }}>
          {summary && `${counts.passed} of ${counts.passed + counts.failed} passed`}
          {counts.excluded > 0 && `, ${plural(counts.excluded, "run")} not counted`}
        </Typography>
      </TableCell>
      <TableCell>
        <StatusChip status={benchmark.status} />
      </TableCell>
      <TableCell sx={{ pr: 0, whiteSpace: "nowrap" }}>
        <Box component="span" sx={{ color: "text.secondary" }}>
          <Time value={benchmark.created_at} />
        </Box>
      </TableCell>
    </TableRow>
  );
}
