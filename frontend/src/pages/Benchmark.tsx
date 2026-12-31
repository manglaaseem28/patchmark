import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  LinearProgress,
  Menu,
  MenuItem,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, read, type Schemas } from "../api/client";
import { type Benchmark, exportUrl, isOpen, queries, type Run } from "../api/queries";
import { StatusChip } from "../components/BenchmarkTable";
import { CompareError, useCompare } from "../components/Compare";
import { Loaded, PageHeader, Panel } from "../components/Page";
import { RATE_EXPLANATION, RateChart } from "../components/RateChart";
import { Legend, RunSquares } from "../components/Runs";
import { SimulatedNotice, Time, To } from "../components/Text";
import { metric, plural, usd } from "../lib/format";
import { stateOf } from "../lib/outcome";

type Summary = Schemas["BenchmarkSummary"];

export function BenchmarkPage() {
  const { id = "" } = useParams();
  const benchmark = useQuery(queries.benchmark(id));
  return (
    <Loaded query={benchmark} height={400}>
      {(benchmark) => <Details benchmark={benchmark} />}
    </Loaded>
  );
}

function Details({ benchmark }: { benchmark: Benchmark }) {
  const summary = useQuery(queries.summary(benchmark));
  const runs = useQuery(queries.runs(benchmark));
  const compare = useCompare(benchmark.id);
  const open = isOpen(benchmark.status);
  const finished = benchmark.completed_run_count + benchmark.failed_run_count;
  return (
    <>
      <PageHeader
        title={benchmark.name}
        parents={[["/benchmarks", "Benchmarks"]]}
        badge={<StatusChip status={benchmark.status} />}
        actions={
          <>
            {open && <CancelButton benchmark={benchmark} />}
            {!open && (
              <Button component={Link} to={againUrl(benchmark, summary.data)}>
                Run again
              </Button>
            )}
            {!open && (summary.data?.models.length ?? 0) > 1 && (
              <Button
                variant="outlined"
                onClick={() => compare.mutate(undefined)}
                loading={compare.isPending}
              >
                Compare blind
              </Button>
            )}
            <DownloadButton benchmark={benchmark} />
          </>
        }
      >
        <To to={`/tasks/${benchmark.task}`}>{benchmark.task}</To> version {benchmark.task_version} ·{" "}
        {plural(benchmark.runs_per_model, "run")} per model ·{" "}
        {benchmark.budget_usd !== null && `budget ${usd(benchmark.budget_usd)} · `}
        started <Time value={benchmark.created_at} />
      </PageHeader>
      <CompareError error={compare.error} />
      {open && (
        <Box role="status" sx={{ mb: 3 }}>
          <Typography variant="body2" sx={{ mb: 0.75 }}>
            {finished} of {plural(benchmark.expected_run_count, "run")} finished
          </Typography>
          <LinearProgress
            variant="determinate"
            aria-label="Finished runs"
            value={(finished / benchmark.expected_run_count) * 100}
            sx={{ height: 6, borderRadius: 1 }}
          />
        </Box>
      )}
      <Loaded query={summary} height={260}>
        {({ models }) => (
          <>
            {models.some((model) => model.is_simulated) && (
              <SimulatedNotice all={models.every((model) => model.is_simulated)} />
            )}
            <Panel title="How often each model solved the task" description={RATE_EXPLANATION}>
              <RateChart
                rows={models.map((model) => ({
                  name: model.configuration_name,
                  detail: model.behaviour ?? model.model,
                  count: model.outcomes.passed ?? 0,
                  rate: model.metrics.success_rate ?? { value: null, sample_size: 0 },
                }))}
              />
            </Panel>
            <Panel
              title="Every run"
              description="One square is one independent attempt. Select it to read the patch."
            >
              <Loaded query={runs}>{(runs) => <RunTable models={models} runs={runs} />}</Loaded>
            </Panel>
            <Panel
              title="All measurements"
              description="Costs are estimates from the prices you entered. Point at a name to see what it means."
            >
              <Metrics models={models} />
            </Panel>
          </>
        )}
      </Loaded>
    </>
  );
}

function RunTable({ models, runs }: { models: Summary["models"]; runs: Run[] }) {
  return (
    <>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "minmax(0, 1fr)", sm: "max-content minmax(0, 1fr)" },
          columnGap: 3,
          rowGap: { xs: 0.5, sm: 1.75 },
          alignItems: "center",
        }}
      >
        {models.map(({ configuration_name }) => (
          <Box key={configuration_name} sx={{ display: "contents" }}>
            <Typography sx={{ fontWeight: 600 }}>{configuration_name}</Typography>
            <Box sx={{ mb: { xs: 1.5, sm: 0 } }}>
              <RunSquares
                runs={runs.filter((run) => run.configuration_name === configuration_name)}
              />
            </Box>
          </Box>
        ))}
      </Box>
      <Legend states={runs.map(stateOf)} />
    </>
  );
}

function Metrics({ models }: { models: Summary["models"] }) {
  const definitions = useQuery(queries.metrics());
  return (
    <Loaded query={definitions} height={400}>
      {(definitions) => (
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ pl: 0 }}>Metric</TableCell>
                {models.map((model) => (
                  <TableCell key={model.configuration_name}>{model.configuration_name}</TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {definitions.map((definition) => (
                <TableRow key={definition.name}>
                  <TableCell component="th" scope="row" sx={{ pl: 0, whiteSpace: "nowrap" }}>
                    <Tooltip title={definition.description} describeChild placement="right">
                      <Box component="span" tabIndex={0} sx={{ borderBottom: "1px dotted" }}>
                        {definition.label}
                      </Box>
                    </Tooltip>
                    {definition.estimated && " (estimate)"}
                  </TableCell>
                  {models.map((model) => (
                    <MetricCell
                      key={model.configuration_name}
                      definition={definition}
                      value={model.metrics[definition.name]}
                    />
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Loaded>
  );
}

type MetricCellProps = {
  definition: Schemas["MetricDefinition"];
  value: Schemas["MetricValue"] | undefined;
};

function MetricCell({ definition, value }: MetricCellProps) {
  return (
    <TableCell sx={{ whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>
      {value ? metric(definition, value) : "–"}
      {value?.value != null && (
        <Box component="span" sx={{ color: "text.secondary", ml: 1, fontSize: 12.5 }}>
          n={value.sample_size}
        </Box>
      )}
    </TableCell>
  );
}

function againUrl(benchmark: Benchmark, summary: Summary | undefined): string {
  const query = new URLSearchParams({
    task: benchmark.task,
    runs: String(benchmark.runs_per_model),
  });
  for (const model of summary?.models ?? []) query.append("model", model.configuration_name);
  return `/benchmarks/new?${query}`;
}

function DownloadButton({ benchmark }: { benchmark: Benchmark }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const close = () => setAnchor(null);
  const files = [
    ["html", "Results page to share"],
    ["csv", "Spreadsheet (CSV)"],
    ["json", "Everything (JSON)"],
  ] as const;
  return (
    <>
      <Button variant="outlined" aria-haspopup="menu" onClick={(e) => setAnchor(e.currentTarget)}>
        Download
      </Button>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={close}>
        {files.map(([format, label]) => (
          <MenuItem
            key={format}
            component="a"
            href={exportUrl(benchmark.id, format)}
            onClick={close}
          >
            {label}
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}

function CancelButton({ benchmark }: { benchmark: Benchmark }) {
  const [asking, setAsking] = useState(false);
  const client = useQueryClient();
  const cancel = useMutation({
    mutationFn: () =>
      read(
        api.POST("/api/v1/benchmarks/{benchmark_id}/cancel", {
          params: { path: { benchmark_id: benchmark.id } },
        }),
      ),
    onSuccess: () => {
      setAsking(false);
      return client.invalidateQueries({ queryKey: ["benchmarks"] });
    },
  });
  return (
    <>
      <Button
        color="error"
        disabled={benchmark.status === "cancelling"}
        onClick={() => setAsking(true)}
      >
        {benchmark.status === "cancelling" ? "Cancelling" : "Cancel"}
      </Button>
      <Dialog open={asking} onClose={() => setAsking(false)}>
        <DialogTitle>Cancel this benchmark?</DialogTitle>
        <DialogContent>
          <DialogContentText>
            Finished runs are kept. A request that a provider is already working on still costs
            money.
          </DialogContentText>
          {cancel.error && (
            <Alert severity="error" sx={{ mt: 2 }}>
              {cancel.error.message}
            </Alert>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setAsking(false)}>Keep running</Button>
          <Button color="error" onClick={() => cancel.mutate()} loading={cancel.isPending}>
            Cancel benchmark
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
